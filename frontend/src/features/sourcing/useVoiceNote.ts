import { useCallback, useEffect, useRef, useState } from "react";

interface Live {
  recorder: MediaRecorder;
  stream: MediaStream;
  chunks: BlobPart[];
  startedAt: number;
}

/** Record a short spoken comment in the browser. The microphone is never left open behind a closed screen. */
export function useVoiceNote() {
  const [recording, setRecording] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [note, setNote] = useState<Blob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const live = useRef<Live | null>(null);
  const timer = useRef<number | undefined>(undefined);

  const release = useCallback(() => {
    window.clearInterval(timer.current);
    live.current?.stream.getTracks().forEach((track) => track.stop());
    live.current = null;
  }, []);

  useEffect(
    () => () => {
      if (live.current && live.current.recorder.state !== "inactive") live.current.recorder.stop();
      release();
    },
    [release],
  );

  const start = useCallback(async () => {
    if (live.current) return;
    setError(null);
    setNote(null);
    setElapsed(0);
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (cause) {
      const denied = cause instanceof DOMException && cause.name === "NotAllowedError";
      setError(denied ? "Microphone access was denied. You can type it instead." : "The microphone didn't start. You can type it instead.");
      return;
    }
    let recorder: MediaRecorder;
    try {
      const mimeType = ["audio/webm;codecs=opus", "audio/webm"].find((type) => MediaRecorder.isTypeSupported(type));
      recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
    } catch {
      stream.getTracks().forEach((track) => track.stop());
      setError("This browser can't record. You can type it instead.");
      return;
    }
    const session: Live = { recorder, stream, chunks: [], startedAt: Date.now() };
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) session.chunks.push(event.data);
    };
    live.current = session;
    recorder.start(1000);
    setRecording(true);
    timer.current = window.setInterval(() => setElapsed(Math.round((Date.now() - session.startedAt) / 1000)), 500);
  }, []);

  const stop = useCallback(async () => {
    const session = live.current;
    if (!session || session.recorder.state === "inactive") return;
    const stopped = new Promise<void>((resolve) => (session.recorder.onstop = () => resolve()));
    session.recorder.stop();
    await stopped;
    release();
    setRecording(false);
    const blob = new Blob(session.chunks, { type: session.recorder.mimeType || "audio/webm" });
    if (blob.size === 0) setError("Nothing was recorded. Try again, or type it.");
    else setNote(blob);
  }, [release]);

  const clear = useCallback(() => {
    setNote(null);
    setElapsed(0);
    setError(null);
  }, []);

  return { recording, elapsed, note, error, start, stop, clear };
}

export type VoiceNote = ReturnType<typeof useVoiceNote>;
