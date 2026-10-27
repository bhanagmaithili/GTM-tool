import { useCallback, useEffect, useRef, useState } from "react";

import { useGetCallRecording } from "@/shared/api/generated/calls/calls";
import { retryRecording, uploadRecording } from "@/shared/api/legacyCalls";
import { acknowledgeRecording, recordingConsent } from "./recordingConsent";

export type RecorderPhase = "idle" | "recording" | "uploading" | "processing" | "ready" | "failed";

const TICK_MS = 200;
const POLL_MS = 3000;
const SILENCE_WINDOW_MS = 30_000;
const SILENCE_PROMPT_MS = 25_000;
// Below this RMS the laptop mic hears breathing and air conditioning, not a voice.
const SPEECH_RMS = 0.012;

interface Target {
  prospectId?: string;
  dealId?: string;
}

interface Live {
  recorder: MediaRecorder;
  stream: MediaStream;
  audio: AudioContext;
  chunks: BlobPart[];
  startedAt: number;
  pausedMs: number;
  pausedAt: number | null;
  frames: { at: number; rms: number }[];
  consent: string;
}

/**
 * Records the laptop microphone during a call (the phone on speaker), uploads
 * it for transcription and follows it until the AI disposition is ready.
 * `finish()` is what saving a call awaits: it stops and uploads a running
 * recording, or waits for an upload in flight, and resolves to the id to attach.
 */
export function useRecorder({ prospectId, dealId }: Target) {
  const [phase, setPhase] = useState<RecorderPhase>("idle");
  const [error, setError] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [level, setLevel] = useState(0);
  const [paused, setPaused] = useState(false);
  const [silent, setSilent] = useState(false);
  const [consentAt, setConsentAt] = useState(recordingConsent);
  const [nudge, setNudge] = useState(false);
  const [recordingId, setRecordingId] = useState<string | null>(null);
  const live = useRef<Live | null>(null);
  const tick = useRef<number | undefined>(undefined);
  const upload = useRef<Promise<string | null> | null>(null);
  const mounted = useRef(true);

  const processing = phase === "processing";
  const recording = useGetCallRecording(recordingId ?? "", {
    query: { enabled: Boolean(recordingId), refetchInterval: processing ? POLL_MS : false },
  });
  const status = recording.data?.status;
  useEffect(() => {
    if (!processing || !status) return;
    if (status === "ready") setPhase("ready");
    if (status === "failed") {
      setPhase("failed");
      setError(recording.data?.failure_reason || "Transcription failed.");
    }
  }, [processing, status, recording.data?.failure_reason]);

  const teardown = useCallback(() => {
    window.clearInterval(tick.current);
    const current = live.current;
    live.current = null;
    if (!current) return;
    current.stream.getTracks().forEach((track) => track.stop());
    if (current.audio.state !== "closed") void current.audio.close().catch(() => undefined);
  }, []);

  // Never leave the microphone open behind a closed screen.
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (live.current && live.current.recorder.state !== "inactive") live.current.recorder.stop();
      teardown();
    };
  }, [teardown]);

  const acknowledge = () => {
    setConsentAt(acknowledgeRecording());
    setNudge(false);
  };

  const start = useCallback(async () => {
    const consent = recordingConsent();
    if (!consent) {
      setNudge(true);
      return;
    }
    if (live.current) return;
    setError(null);
    setSilent(false);
    setElapsed(0);
    setRecordingId(null);
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (cause) {
      if (mounted.current) {
        const denied = cause instanceof Error && cause.name === "NotAllowedError";
        setError(denied ? "Microphone access was denied. You can still log the call by hand." : "The microphone didn't start. You can still log the call by hand.");
      }
      return;
    }
    if (!mounted.current) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }
    const audio = new AudioContext();
    const analyser = audio.createAnalyser();
    analyser.fftSize = 1024;
    audio.createMediaStreamSource(stream).connect(analyser);
    const mimeType = ["audio/webm;codecs=opus", "audio/webm"].find((type) => MediaRecorder.isTypeSupported(type));
    const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
    const session: Live = { recorder, stream, audio, chunks: [], startedAt: Date.now(), pausedMs: 0, pausedAt: null, frames: [], consent };
    recorder.ondataavailable = (event) => event.data.size > 0 && session.chunks.push(event.data);
    live.current = session;
    recorder.start();
    setPhase("recording");

    const samples = new Float32Array(analyser.fftSize);
    let prompted = false;
    tick.current = window.setInterval(() => {
      if (session.pausedAt) return;
      const now = Date.now();
      const spoken = now - session.startedAt - session.pausedMs;
      setElapsed(Math.floor(spoken / 1000));
      analyser.getFloatTimeDomainData(samples);
      const rms = Math.sqrt(samples.reduce((sum, value) => sum + value * value, 0) / samples.length);
      setLevel(Math.min(1, Math.sqrt(rms * 8)));
      session.frames = [...session.frames.filter((frame) => frame.at >= now - SILENCE_WINDOW_MS), { at: now, rms }];
      if (!prompted && spoken >= SILENCE_PROMPT_MS) {
        prompted = true;
        if (session.frames.filter((frame) => frame.rms > SPEECH_RMS).length < 5) setSilent(true);
      }
    }, TICK_MS);
  }, []);

  const stop = useCallback(
    async (discard = false): Promise<string | null> => {
      const session = live.current;
      if (!session || session.recorder.state === "inactive") return null;
      const stopped = new Promise<void>((resolve) => (session.recorder.onstop = () => resolve()));
      if (session.pausedAt) session.pausedMs += Date.now() - session.pausedAt;
      session.recorder.stop();
      await stopped;
      teardown();
      setPaused(false);
      setSilent(false);
      const seconds = Math.max(0, Math.round((Date.now() - session.startedAt - session.pausedMs) / 1000));
      const blob = new Blob(session.chunks, { type: session.recorder.mimeType || "audio/webm" });
      if (discard || blob.size === 0) {
        if (mounted.current) {
          setPhase(discard ? "idle" : "failed");
          setError(discard ? null : "The recording was empty, so nothing was uploaded.");
        }
        return null;
      }
      if (mounted.current) setPhase("uploading");
      const pending = uploadRecording({ audio: blob, prospectId, dealId, consentAcknowledgedAt: session.consent, durationSeconds: seconds }).then(
        (created) => {
          if (mounted.current) {
            setRecordingId(created.id);
            setPhase("processing");
          }
          return created.id;
        },
      );
      upload.current = pending;
      try {
        return await pending;
      } catch (cause) {
        if (mounted.current) {
          setPhase("failed");
          setError(cause instanceof Error ? cause.message : "The recording didn't upload.");
        }
        throw cause;
      } finally {
        if (upload.current === pending) upload.current = null;
      }
    },
    [dealId, prospectId, teardown],
  );

  const pause = () => {
    const session = live.current;
    if (!session || session.recorder.state !== "recording") return;
    session.recorder.pause();
    session.pausedAt = Date.now();
    setPaused(true);
  };

  const resume = () => {
    const session = live.current;
    if (!session || session.recorder.state !== "paused" || !session.pausedAt) return;
    session.pausedMs += Date.now() - session.pausedAt;
    session.pausedAt = null;
    session.recorder.resume();
    setPaused(false);
  };

  const finish = useCallback(async (): Promise<string | null> => {
    if (live.current) return stop();
    if (upload.current) return upload.current;
    return recordingId;
  }, [recordingId, stop]);

  const reset = () => {
    setRecordingId(null);
    setError(null);
    setPhase("idle");
  };

  /** Transcribe again; the server keeps the audio for about 30 minutes. */
  const retry = async () => {
    if (!recordingId) return;
    setError(null);
    try {
      await retryRecording(recordingId);
      setPhase("processing");
      void recording.refetch();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The retry didn't start.");
    }
  };

  return {
    phase,
    error,
    elapsed,
    level,
    paused,
    silent,
    consentAt,
    nudge,
    recordingId,
    recording: recording.data,
    busy: phase === "recording" || phase === "uploading",
    acknowledge,
    start,
    stop,
    pause,
    resume,
    finish,
    reset,
    retry,
    keepGoing: () => setSilent(false),
  };
}

export type Recorder = ReturnType<typeof useRecorder>;
