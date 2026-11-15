"""Every kind of text the CRM writes for a rep, and how it's written until someone changes it."""
from __future__ import annotations

from dataclasses import dataclass

VOICE = "voice"
EMAIL_NEW = "email_new"
EMAIL_REPLY = "email_reply"
LINKEDIN_CONNECT = "linkedin_connect"
LINKEDIN_MESSAGE = "linkedin_message"
SIGNAL_TOUCH = "signal_touch"
EMAIL_INBOUND = "email_inbound"
LINKEDIN_INBOUND = "linkedin_inbound"
FEEDBACK_READ = "feedback_read"

# Text for someone who came in as a lead (a reply to their interest, not a cold touch). These stay OFF until someone saves them in Settings → Prompts
# (replies and later follow-ups keep their own prompts; a saved row is what turns one on; Reset to how it started turns it off again): until then the usual key for the channel is used.
INBOUND_OF = {EMAIL_NEW: EMAIL_INBOUND, LINKEDIN_CONNECT: LINKEDIN_INBOUND, LINKEDIN_MESSAGE: LINKEDIN_INBOUND}

MAX_SAMPLES = 5
MAX_INSTRUCTIONS = 4000
MAX_SAMPLE = 2000


@dataclass(frozen=True)
class PromptInfo:
    label: str
    description: str
    default: str


PROMPTS: dict[str, PromptInfo] = {
    VOICE: PromptInfo(
        "Voice and tone",
        "Goes with everything below, so this is the place to say how the team sounds.",
        "Write like a person, not a sales tool: plain words, short sentences, in the first person as the rep. Start from their situation, not ours. "
        "Say one specific thing that shows you looked. No flattery, no hype, no marketing phrasing, no em dashes and no emoji.",
    ),
    EMAIL_NEW: PromptInfo(
        "Email, new thread",
        "A first email, or a later one that starts a new thread with a different angle.",
        "60-120 words, plain text. One specific reason for writing to this person now, one line on how we help teams like theirs, and one question as the call to action. "
        "No links and no attachments in a first email. The subject is a few plain words, the way a colleague would write it.",
    ),
    EMAIL_REPLY: PromptInfo(
        "Email, reply in thread",
        "A follow-up that goes in the same thread as the email before it.",
        "40-80 words, plain text. Add one new useful point rather than repeating the last email, and never say you're just following up. End with one easy question. Leave the subject empty.",
    ),
    LINKEDIN_CONNECT: PromptInfo(
        "LinkedIn connection note",
        "The short note on a connection request.",
        "Under 200 characters. One specific thing about them or their work, and why you'd like to connect. No pitch, no link and no ask for a meeting. For C-level, leaving it empty is fine.",
    ),
    LINKEDIN_MESSAGE: PromptInfo(
        "LinkedIn message",
        "A message to someone who's accepted your connection request.",
        "Under 60 words, like a message to someone you've just met. Pick up from something specific, and end with one easy question. No link in the first message.",
    ),
    SIGNAL_TOUCH: PromptInfo(
        "Signal touch",
        "An extra touch when something's just happened: a new role, a post, a hiring push.",
        "Under 60 words. Open with what just happened, in a natural way, and don't overplay it. Link it to why it might matter to them, then one easy question.",
    ),
    EMAIL_INBOUND: PromptInfo(
        "Email, inbound lead",
        "Used instead of the new-thread email prompt for someone who came to Beacon themselves (a form, an event, content they asked for). Off until saved here.",
        "This person came to Beacon; this is a reply to their interest, not a cold touch. Open by naming what they did in plain words, taken only from the lead context (the form they filled, "
        "the event and what was discussed, the content they asked for). Never invent a detail that is not in the context; if the context is thin, say only that they got in touch. "
        "Do not introduce Beacon at length and do not pitch. One short line on why Beacon may be relevant to their role, then one clear ask: two possible times for a 30-minute walkthrough, "
        "or one question about their implementation or onboarding work. Email under 90 words. For an event lead, mention the event by name and, if the notes hold a topic from the conversation, "
        "that topic. The sender is the assigned rep; never name an executive as the owner of the next step.",
    ),
    LINKEDIN_INBOUND: PromptInfo(
        "LinkedIn, inbound lead",
        "Used instead of the LinkedIn note and message prompts for someone who came to Beacon themselves. Off until saved here.",
        "This person came to Beacon; this is a reply to their interest, not a cold touch. Name what they did in plain words, taken only from the lead context, and never invent a detail that is not "
        "there; if the context is thin, say only that they got in touch. No pitch. One clear ask: a time for a 30-minute walkthrough, or one question about their implementation or onboarding work. "
        "Under 50 words (a connection note stays under 200 characters). For an event lead, mention the event by name. The sender is the assigned rep; never name an executive as the owner of the next step.",
    ),
    FEEDBACK_READ: PromptInfo(
        "Reading feedback",
        "How the AI read suggests a title, category and solution for new feedback, once an approver turns it on. Its safety rules aren't here, and can't be changed.",
        "Give it a short title that says what's wrong or wanted. Write the solution for a developer: what to change, in one to three plain sentences. If you can't tell from what they said, say what to find out first. "
        "Call it a duplicate only if an open task is clearly asking for the same change.",
    ),
}
