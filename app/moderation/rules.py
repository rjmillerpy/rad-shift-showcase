"""The site's rules: a short list, and the only reasons a moderator may act.

Decided 2026-12-13: opinions are never a reason to act, however unpopular.
Decided 2026-12-26: no pornography anywhere (the site is for 14 and over).
Decided 2026-12-28: posts encouraging suicide or self-harm, or giving methods,
are removed, never just labelled (roadmap Phase 2).
Group chats can add rules of their own (app/groups/rules.py) but can't
loosen these.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class SiteRule:
    key: str
    title: str
    text: str
    # Serious enough that a permanent ban needs no earlier, lighter action.
    severe: bool = False


SITE_RULES: tuple[SiteRule, ...] = (
    SiteRule("illegal", "Illegal content", "Content that is against the law.", severe=True),
    SiteRule(
        "threats", "Threats", "Threatening to hurt someone, or urging others to.", severe=True
    ),
    SiteRule("harassment", "Harassment", "Repeatedly targeting someone who wants it to stop."),
    SiteRule("doxxing", "Doxxing", "Posting someone's private details without their consent."),
    SiteRule("spam", "Spam", "Bulk, repeated or automated posting nobody asked for."),
    SiteRule("scams", "Scams", "Tricking people out of money, accounts or information."),
    SiteRule(
        "porn",
        "Pornography",
        "Sexually explicit images, video, audio or writing, or links to them. Nudity in art, "
        "health or education is fine when it isn't sexual.",
    ),
    SiteRule(
        "self_harm",
        "Encouraging suicide or self-harm",
        "Urging anyone to end their life or hurt themselves, or describing how. Talking about "
        "how you feel, asking for help and sharing recovery are always welcome.",
    ),
    SiteRule(
        "minors",
        "Sexual content involving minors",
        "Any sexual content involving someone under 18.",
        severe=True,
    ),
)
RULES_BY_KEY = {rule.key: rule for rule in SITE_RULES}
PRINCIPLE = "Opinions are never a reason to act, however unpopular."


def rule_title(key: str | None) -> str | None:
    rule = RULES_BY_KEY.get(key or "")
    return rule.title if rule else None
