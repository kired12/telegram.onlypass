from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PremiumEmoji:
    fallback: str
    custom_id: str

    @property
    def html(self) -> str:
        return f'<tg-emoji emoji-id="{self.custom_id}">{self.fallback}</tg-emoji>'


EMOJI = {
    "add": PremiumEmoji("➕", "5226945370684140473"),
    "money": PremiumEmoji("💰", "5375296873982604963"),
    "calendar": PremiumEmoji("📆", "5431897022456145283"),
    "time": PremiumEmoji("⏰", "5413704112220949842"),
    "notification": PremiumEmoji("🔔", "5242628160297641831"),
    "waiting": PremiumEmoji("⏳", "5451732530048802485"),
    "success": PremiumEmoji("✅", "5427009714745517609"),
    "error": PremiumEmoji("❌", "5465665476971471368"),
    "edit": PremiumEmoji("✏️", "5334673106202010226"),
    "report": PremiumEmoji("📊", "5431577498364158238"),
    "note": PremiumEmoji("📝", "5334882760735598374"),
    "search": PremiumEmoji("🔍", "5188217332748527444"),
    "archive": PremiumEmoji("📂", "5431721976769027887"),
    "idea": PremiumEmoji("💡", "5472146462362048818"),
}


def icon(name: str) -> str:
    return EMOJI[name].custom_id


def mark(name: str, *, rich: bool = False) -> str:
    emoji = EMOJI[name]
    return emoji.html if rich else emoji.fallback
