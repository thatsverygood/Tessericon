import os

import httpx


class Telegram:
    """Never pass the token URL, chat ID or server error text into logs."""

    def __init__(self):
        self.token = os.environ["TELEGRAM_BOT_TOKEN"].strip()
        self.chat = os.environ["TELEGRAM_CHAT_ID"].strip()
        if not self.token or not self.chat.lstrip("-").isdigit():
            raise ValueError("invalid Telegram configuration")

    async def send(self, group):
        buttons = []
        for i, n in enumerate(group, 1):
            row = [
                {"text": name if len(group) == 1 else f"{i} · {name}", "url": url}
                for name, url in n.links.items()
            ]
            if row:
                buttons.append(row if len(group) == 1 else row[:1])
        payload = {
            "chat_id": self.chat,
            "text": "\n\n".join(n.text for n in group),
            "link_preview_options": {"is_disabled": True},
        }
        if buttons:
            payload["reply_markup"] = {"inline_keyboard": buttons}
        try:
            async with httpx.AsyncClient(timeout=12) as client:
                res = await client.post(
                    f"https://api.telegram.org/bot{self.token}/sendMessage", json=payload
                )
                data = res.json()
                if res.status_code == 200 and data.get("ok") is True:
                    return None
                if res.status_code == 429:
                    return max(1, int(data["parameters"]["retry_after"]))
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            pass
        return 180
