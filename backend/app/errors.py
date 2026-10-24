"""Errors as codes, phrased at the edge (review S6, A11).

Domain code raises an `AppError` with an `ErrorCode` and the facts the wording needs (a
limit, a field name). The API turns the code into a learner-facing sentence
(app/api/wording.py) and sends both, so internal detail (provider errors, SQL, setting
names) never reaches the browser, and another UI or language can phrase codes its own way.
Detail for operators goes to the logs and the audit trail.
"""

from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    # not found (404): never says whether someone else's thing exists
    MAP_NOT_FOUND = "map_not_found"
    LESSON_NOT_FOUND = "lesson_not_found"
    ASSESSMENT_NOT_FOUND = "assessment_not_found"
    CONCEPT_NOT_FOUND = "concept_not_found"
    NOTE_NOT_FOUND = "note_not_found"
    DOCUMENT_NOT_FOUND = "document_not_found"  # no such terms or policy (D67)
    USER_NOT_FOUND = "user_not_found"
    TOO_MANY_INVITES = "too_many_invites"  # open invites one person may have (D56)
    GROUP_NOT_FOUND = "group_not_found"
    SHARE_NOT_FOUND = "share_not_found"
    NOTHING_TO_SHARE = "nothing_to_share"  # the map isn't drawn yet, or failed (D60)
    SHARE_WITH_YOURSELF = "share_with_yourself"
    FEATURE_NOT_FOUND = "feature_not_found"
    FEATURE_OFF = "feature_off"  # a flagged feature this learner doesn't have (D56)
    INVITE_NOT_FOUND = "invite_not_found"
    EMAIL_NOT_SENT = "email_not_sent"  # the mail server refused it (e.g. SES sandbox)
    # doesn't fit the current state (409)
    MAP_NOT_APPROVED = "map_not_approved"
    MAP_NOT_READY_TO_APPROVE = "map_not_ready_to_approve"
    SESSION_FINISHED = "session_finished"
    CHOOSE_WHAT_NEXT = "choose_what_next"  # passed at 100%: More questions or Next lesson
    NOT_CONFIDENT_YET = "not_confident_yet"
    CHANGED_MEANWHILE = "changed_meanwhile"
    ASSESSMENT_FINISHED = "assessment_finished"
    AGREEMENT_OUT_OF_DATE = "agreement_out_of_date"  # a document changed while it was open
    PERSONAL_INFO_FOUND = "personal_info_found"  # the learner is asked first (D62)
    # bad input (422)
    EMPTY_TEXT = "empty_text"  # params: field
    TEXT_TOO_LONG = "text_too_long"  # params: field, max_length
    UNKNOWN_OPTION = "unknown_option"  # params: field
    LEARNER_NEEDED = "learner_needed"
    # limits (403 for maps, 429 for spend and load)
    MAP_LIMIT_ANONYMOUS = "map_limit_anonymous"  # params: limit
    MAP_LIMIT_ACCOUNT = "map_limit_account"  # params: limit
    SPEND_LIMIT_ANONYMOUS = "spend_limit_anonymous"
    SPEND_LIMIT_ACCOUNT = "spend_limit_account"
    DAILY_BUDGET_REACHED = "daily_budget_reached"
    BUSY = "busy"
    RATE_LIMITED = "rate_limited"
    TOO_LARGE = "too_large"  # a request body over the cap
    # accounts (401)
    SIGN_IN_FIRST = "sign_in_first"
    SIGN_IN_EXPIRED = "sign_in_expired"
    NOTHING_TO_SAVE = "nothing_to_save"
    VERIFICATION_FAILED = "verification_failed"  # an email link that's used, expired or wrong
    INVITE_ONLY = "invite_only"  # invite-only mode, and this learner isn't invited (D38)
    ADMINS_ONLY = "admins_only"
    ANONYMOUS_BUDGET_REACHED = "anonymous_budget_reached"  # review S20
    TOO_MANY_NEW_LEARNERS = "too_many_new_learners"  # from one address today (S20)
    ACCOUNT_LOCKED = "account_locked"  # by an admin (D61)
    AGREEMENT_NEEDED = "agreement_needed"  # the current terms aren't agreed to yet (D67)
    ADMIN_NEEDS_MFA = "admin_needs_mfa"  # admin powers need two-step sign-in (S18)
    ADMIN_SIGN_IN_AGAIN = "admin_sign_in_again"  # this session predates two-step (D48)
    ADMIN_SIGN_IN_OLD = "admin_sign_in_old"  # signed in more than 12 hours ago (D75)
    MFA_CODE_WRONG = "mfa_code_wrong"
    NOTHING_TO_REWRITE = "nothing_to_rewrite"  # only an open lesson's text (D54)
    NOTHING_TO_REVIEW = "nothing_to_review"  # review is for quick checks; lessons show theirs
    CONFIRM_WITH_EMAIL = "confirm_with_email"  # deleting your account: type your email (D52)
    MAIN_ADMIN_ACCOUNT = "main_admin_account"  # the ADMIN_EMAIL account can't delete itself
    BAD_SETTING = "bad_setting"  # an admin's change was refused, with the reason (D38)
    # a map that couldn't be drawn (stored on the curriculum, shown on its page)
    GENERATION_FAILED = "generation_failed"
    GENERATION_INTERRUPTED = "generation_interrupted"
    GENERATION_DECLINED = "generation_declined"
    # the service (5xx)
    AI_DECLINED = "ai_declined"
    AI_FAILED = "ai_failed"
    MISCONFIGURED = "misconfigured"
    INTERNAL = "internal"


class AppError(Exception):
    """An error the learner may see, as a code plus the facts its wording needs."""

    def __init__(self, code: ErrorCode, **params: Any) -> None:
        super().__init__(code.value if not params else f"{code.value} {params}")
        self.code = code
        self.params = params
