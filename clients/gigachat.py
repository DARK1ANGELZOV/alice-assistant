import httpx
import uuid
import logging
import ast
import json
from typing import Optional
from config import settings

logger = logging.getLogger(__name__)

class GigaChatClient:
    def __init__(self):
        self.credentials = settings.GIGACHAT_CREDENTIALS
        self.space_id = settings.GIGACHAT_ID
        self.token_url = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
        self.api_url = "https://gigachat.devices.sberbank.ru/api/v1/chat/completions"
        self._access_token: Optional[str] = None

    async def _get_token(self) -> str:
        if self._access_token:
            return self._access_token

        headers = {
            "Authorization": f"Basic {self.credentials}",
            "RqUID": str(uuid.uuid4()),
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        }
        data = {"scope": settings.GIGACHAT_SCOPE}

        async with httpx.AsyncClient(verify=False) as client:
            response = await client.post(self.token_url, headers=headers, data=data)
            if response.is_error:
                logger.error(
                    "GigaChat OAuth error %s: %s",
                    response.status_code,
                    response.text,
                )
            response.raise_for_status()
            res_json = response.json()
            self._access_token = res_json["access_token"]
            return self._access_token

    async def generate_structured_protocol(self, aggregated_text: str) -> str:
        token = await self._get_token()
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
            "X-Space-ID": self.space_id
        }
        
        system_prompt = (
            "Ты — профессиональный ИИ-ассистент. Сформируй структурированный протокол задач из сырых заметок. "
            "Выдели задачи, личные напоминания и идеи. Верни ответ СТРОГО в формате JSON без markdown-разметки (без ```json). "
            "Схема JSON:\n"
            "{\n"
            "  'tasks': [{'title': 'Название задачи', 'context': 'Подробности', 'assignee': 'Исполнитель'}],\n"
            "  'ideas': ['Идея 1']\n"
            "}"
        )

        payload = {
            "model": "GigaChat",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Вот заметки за день:\n{aggregated_text}"}
            ],
            "temperature": 0.1
        }

        async with httpx.AsyncClient(verify=False) as client:
            try:
                response = await client.post(self.api_url, headers=headers, json=payload, timeout=30.0)
                response.raise_for_status()
                res_data = response.json()
                return self._normalize_protocol_json(
                    res_data["choices"][0]["message"]["content"]
                )
            except Exception as e:
                logger.error(f"Ошибка при вызове GigaChat API: {e}")
                raise

    @staticmethod
    def _normalize_protocol_json(content: str) -> str:
        cleaned = content.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.removeprefix("```json").removeprefix("```")
            cleaned = cleaned.removesuffix("```").strip()

        try:
            protocol = json.loads(cleaned)
        except json.JSONDecodeError:
            protocol = ast.literal_eval(cleaned)

        if not isinstance(protocol, dict):
            raise ValueError("GigaChat returned a protocol that is not a JSON object")

        return json.dumps(protocol, ensure_ascii=False)
