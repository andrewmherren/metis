"""Learner-facing wording for the codes the engine and use cases return (TECH_SPEC D31).

All the sentences live here, at the edge, so another UI (or language) can phrase them its own
way from the same codes. The API sends both: the code to act on, the text to show.
"""

from typing import Any

from app.engine import LoadReading, LoadReason, RouteTag
from app.errors import ErrorCode
from app.learning import WhyCode

ROUTE_TAGS: dict[RouteTag, str] = {
    RouteTag.MOST_IMPORTANT: "Most important next",
    RouteTag.SHORTEST_TO_GOAL: "Shortest path to your goal",
    RouteTag.ELECTIVE: "Elective",
}


def why(code: WhyCode | None, area: str) -> str:
    """Why this session was picked (shown above it)."""
    match code:
        case WhyCode.CHOSEN:
            return "You chose this."
        case WhyCode.NEXT_IN_AREA:
            return f"The next step in {area}."
        case WhyCode.CONTINUE:
            return "Picking up where you left off."
        case WhyCode.REVIEW:
            return "It's been a while: a quick review so it sticks."
        case WhyCode.VERIFY:
            return "You skipped past this earlier: a quick check that it's solid."
        case WhyCode.PROBE:
            return "Checking what you already know, so the lesson starts at the right level."
        case WhyCode.RETRIEVAL:
            return "A quick review, a little early: recalling it before it fades helps it stick."
        case WhyCode.RETRIEVAL_RESET:
            return "A quick review of something you know, to reset your focus."
        case WhyCode.PRACTICE:
            return "You chose to practice this."
    return ""


def suggestion(target_title: str, leads_to_itself: bool) -> str:
    """Why "Suggest a path" recommends an option."""
    if leads_to_itself:
        return f"“{target_title}” is the most important idea you can learn next."
    return f"It leads to “{target_title}”, the most important idea still ahead of you."


def load_reason(reading: LoadReading) -> str:
    """The learning gauge's one-line reason."""
    match reading.reason:
        case LoadReason.FRESH:
            return "Fresh and ready"
        case LoadReason.SHARP:
            return "Your answers are sharp"
        case LoadReason.ACCURACY:
            return "Accuracy on ideas you'd mastered is dropping"
        case LoadReason.LATENCY:
            return "You're answering more slowly than usual"
        case LoadReason.DAILY:
            hours, minutes = divmod(round(reading.today_minutes), 60)
            spent = f"{hours}h {minutes}m" if hours else f"{minutes} minutes"
            return f"You've studied about {spent} today"


# Errors (review S6, A11). Nothing internal reaches this text: only the code and its params.
_ERRORS: dict[ErrorCode, str] = {
    ErrorCode.MAP_NOT_FOUND: "We couldn't find that map.",
    ErrorCode.LESSON_NOT_FOUND: "We couldn't find that lesson.",
    ErrorCode.ASSESSMENT_NOT_FOUND: "We couldn't find that assessment.",
    ErrorCode.NOTE_NOT_FOUND: "We couldn't find that note.",
    ErrorCode.DOCUMENT_NOT_FOUND: "We couldn't find that document.",
    ErrorCode.USER_NOT_FOUND: "We couldn't find that user.",
    ErrorCode.TOO_MANY_INVITES: (
        "You have {limit} invites waiting already. Withdraw one, or wait until they're used."
    ),
    ErrorCode.FEATURE_OFF: "That isn't turned on for your account.",
    ErrorCode.GROUP_NOT_FOUND: "We couldn't find that group.",
    ErrorCode.SHARE_NOT_FOUND: "That shared course isn't waiting for you any more.",
    ErrorCode.NOTHING_TO_SHARE: "Only a map that's been drawn can be shared.",
    ErrorCode.SHARE_WITH_YOURSELF: "That's your own email: share it with someone else.",
    ErrorCode.FEATURE_NOT_FOUND: "There's no such feature.",
    ErrorCode.INVITE_NOT_FOUND: "We couldn't find that invite.",
    ErrorCode.EMAIL_NOT_SENT: "We couldn't send the email just now. Please try again later.",
    ErrorCode.CONCEPT_NOT_FOUND: "That idea isn't on this map.",
    ErrorCode.MAP_NOT_APPROVED: "Approve the concept map before starting lessons.",
    ErrorCode.MAP_NOT_READY_TO_APPROVE: "Only a finished, unapproved map can be approved.",
    ErrorCode.SESSION_FINISHED: "This session is already finished.",
    ErrorCode.CHOOSE_WHAT_NEXT: "Choose More questions or Next lesson first.",
    ErrorCode.NOT_CONFIDENT_YET: "Keep going until the tutor is confident, or move on anyway.",
    ErrorCode.CHANGED_MEANWHILE: "This changed in the meantime. Reload to see the latest.",
    ErrorCode.ASSESSMENT_FINISHED: "This assessment is already finished.",
    ErrorCode.AGREEMENT_OUT_OF_DATE: "That document was just updated. Please read the new version.",
    ErrorCode.PERSONAL_INFO_FOUND: "This seems to include personal information. Not sent yet.",
    ErrorCode.EMPTY_TEXT: "{field} can't be empty.",
    ErrorCode.TEXT_TOO_LONG: "{field} can be at most {max_length} characters.",
    ErrorCode.UNKNOWN_OPTION: "That isn't one of the choices for {field}.",
    ErrorCode.LEARNER_NEEDED: "Something went wrong starting your map. Please try again.",
    ErrorCode.MAP_LIMIT_ANONYMOUS: (
        "You've made {limit:g} maps without an account. Create a free account to make more, "
        "and to keep your progress on any device."
    ),
    ErrorCode.MAP_LIMIT_ACCOUNT: (
        "You've reached the limit of {limit:g} maps. Delete one to make room."
    ),
    ErrorCode.SPEND_LIMIT_ANONYMOUS: (
        "That's today's free tutoring without an account. Create a free account to keep "
        "going, or come back tomorrow."
    ),
    ErrorCode.SPEND_LIMIT_ACCOUNT: (
        "That's today's tutoring for your account. It resets at midnight (UTC)."
    ),
    ErrorCode.DAILY_BUDGET_REACHED: "The tutor is resting for the day. Please come back tomorrow.",
    ErrorCode.BUSY: "Still working on your last request. One moment, then try again.",
    ErrorCode.TOO_LARGE: "That's too much to send at once.",
    ErrorCode.RATE_LIMITED: "That's a lot of requests at once. Please slow down a little.",
    ErrorCode.SIGN_IN_FIRST: "Please sign in first.",
    ErrorCode.SIGN_IN_EXPIRED: "Your sign-in has expired. Please sign in again.",
    ErrorCode.VERIFICATION_FAILED: (
        "That link has expired or was already used. Send yourself a new one from the account menu."
    ),
    ErrorCode.INVITE_ONLY: "We're invite only right now. Check back soon.",
    ErrorCode.ADMINS_ONLY: "That's for admins only.",
    ErrorCode.ANONYMOUS_BUDGET_REACHED: (
        "Lots of people are learning without an account today. Create a free account to keep going."
    ),
    ErrorCode.TOO_MANY_NEW_LEARNERS: (
        "Too many new learners from your connection today. Create a free account, or try "
        "again tomorrow."
    ),
    ErrorCode.ACCOUNT_LOCKED: (
        "Your account is locked. If you think that's a mistake, {contact}. "
        "You can still download or delete your data from Account and security."
    ),
    ErrorCode.AGREEMENT_NEEDED: (
        "Please read and agree to the current terms and privacy policy to keep using the app."
    ),
    ErrorCode.ADMIN_NEEDS_MFA: (
        "Admin tools need two-step sign-in set up here. Set up an authenticator app in your "
        "account menu (again, if it was set up before), then sign back in with its code."
    ),
    ErrorCode.ADMIN_SIGN_IN_AGAIN: (
        "Admin tools need a sign-in that used your authenticator's code. Sign out and back in."
    ),
    ErrorCode.ADMIN_SIGN_IN_OLD: (
        "Admin tools need a sign-in from the last 12 hours. Sign out and back in."
    ),
    ErrorCode.MFA_CODE_WRONG: "That code didn't match. Check the app and try again.",
    ErrorCode.NOTHING_TO_REWRITE: "Only a lesson you're still working on can be rewritten.",
    ErrorCode.NOTHING_TO_REVIEW: "This lesson's text is already above the conversation.",
    ErrorCode.CONFIRM_WITH_EMAIL: "To confirm, type your email address exactly as shown.",
    ErrorCode.MAIN_ADMIN_ACCOUNT: (
        "This is the app's main admin account (ADMIN_EMAIL). Change ADMIN_EMAIL before deleting it."
    ),
    ErrorCode.BAD_SETTING: "Not saved: {reason}",
    ErrorCode.NOTHING_TO_SAVE: "There's nothing to save settings for yet.",
    ErrorCode.GENERATION_FAILED: "Something went wrong drawing the map. Please try again.",
    ErrorCode.GENERATION_INTERRUPTED: "Drawing the map was interrupted. Please try again.",
    ErrorCode.GENERATION_DECLINED: "The AI declined to draw a map for this topic.",
    ErrorCode.AI_DECLINED: "The AI declined this request.",
    ErrorCode.AI_FAILED: "The AI service failed. Please try again.",
    ErrorCode.MISCONFIGURED: "The service isn't set up correctly yet. Please try again later.",
    ErrorCode.INTERNAL: "Something went wrong on our side.",
}


def contact(email: str) -> str:
    """How to reach whoever runs the app, to finish a sentence: SUPPORT_EMAIL or ADMIN_EMAIL."""
    return f"email {email}" if email else "contact whoever runs this app"


def error(code: ErrorCode, params: dict[str, Any] | None = None) -> str:
    """The sentence for an error code; never fails, whatever the params."""
    template = _ERRORS.get(code, _ERRORS[ErrorCode.INTERNAL])
    try:
        return template.format(**{"contact": contact(""), **(params or {})})
    except KeyError, ValueError, IndexError:
        return template.split("{")[0].strip() or _ERRORS[ErrorCode.INTERNAL]


def map_error(stored: str | None) -> str | None:
    """Why a map couldn't be drawn. Maps from before codes stored raw text: not shown."""
    if stored is None:
        return None
    try:
        return error(ErrorCode(stored))
    except ValueError:
        return error(ErrorCode.GENERATION_FAILED)


# A learner's own security log (TECH_SPEC D52): what happened to their account, plainly.
_SECURITY_EVENTS = {
    "account_created": "Account created",
    "anonymous_merged": "Maps made before signing in moved into your account",
    "maps_claimed": "Maps made before accounts existed moved into your account",
    "limit_reached": "Reached a usage limit",
    "map_deleted": "Deleted a map",
    "email_verified": "Email confirmed",
    "admin_granted": "Made an admin",
    "admin_revoked": "Admin rights removed",
    "admin_settings_changed": "Changed the app's settings (admin)",
    "admin_secret_changed": "Changed a model key (admin)",
    "two_step_enabled": "Two-step sign-in set up; every other session signed out",
    "invited": "Invited someone (admin)",
    "invite_revoked": "Withdrew an invite (admin)",
    "invite_accepted": "Joined with an invite",
    "account_relinked": "Account moved to a new sign-in",
    "account_locked": "Account locked by an admin; signed out everywhere",
    "account_unlocked": "Account unlocked by an admin",
}

# The personal-info check (D62): what was found, in the words the question used.
_PERSONAL_KINDS = {
    "email": "an email address",
    "phone": "a phone number",
    "card": "a card number",
    "government_id": "an ID number",
    "bank_account": "a bank account number",
    "ip_address": "an IP address",
    "login": "a password or key",
    "name": "a name",
    "address": "an address",
}
_PERSONAL_CHOICES = {
    "send": "sent it anyway",
    "removed": "took it out and sent the rest",
    "cancel": "didn't send it",
}


_AUDIT_LEVELS = {"off": "Off", "standard": "Anonymous", "full": "Full"}  # as the menu names them


def security_event(kind: str, details: dict[str, Any]) -> str:
    """Only what the learner should see: never another person's email or an admin's id."""
    if kind == "signed_in":
        where = details.get("address")
        device = details.get("device")
        return (
            "Signed in" + (f" from {where}" if where else "") + (f" ({device})" if device else "")
        )
    if kind == "settings_changed" and isinstance(details.get("audit_level"), dict):
        change = details["audit_level"]
        before, after = (_AUDIT_LEVELS.get(change.get(k), "?") for k in ("from", "to"))
        return f"Activity log changed from {before} to {after}"
    if kind == "personal_info_checked":
        kinds = [_PERSONAL_KINDS.get(k, "personal information") for k in details.get("kinds", [])]
        found = " and ".join(kinds) or "personal information"
        choice = _PERSONAL_CHOICES.get(details.get("choice", ""), "chose")
        return f"Warned about {found} in a message; you {choice}"
    return _SECURITY_EVENTS.get(kind, kind.replace("_", " ").capitalize())
