"""Chat has separate, explicit authorization and uses an Agent with no tools."""

import asyncio
import re
from urllib.parse import urlsplit

from agents import Agent, AsyncOpenAI, ModelSettings, OpenAIChatCompletionsModel, RunConfig, Runner
from openai import DefaultAsyncHttpxClient

from .turns import AssistantError, require_prose


def check_teaching_text(message):
    require_prose(message)
    if re.search(
        r"</?(?:script|iframe|object|embed)\b|-----BEGIN [A-Z ]*PRIVATE KEY-----"
        r"|\bBearer\s+[A-Za-z0-9._~+/=-]+|\bsk-[A-Za-z0-9_-]{16,}"
        r"|\b(?:password|passwd|token|secret|api[_ -]?key|user[_ -]?id)\s*[:=]\s*\S+"
        r"|(?:密码|密钥|账号|学号|教师答案|评审结果|成绩)\s*[:：=]\s*\S+"
        r"|\b(?:data:image/|u-[sta]\d{2,}\b)|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}",
        message, re.IGNORECASE,
    ):
        raise AssistantError("private_content", "请移除脚本、凭据和个人信息后再提问。")


def teaching_input(pairs, question):
    history = []
    remaining = 4000
    for user, assistant in pairs:  # Newest first; keep only whole pairs.
        try:
            check_teaching_text(user)
            check_teaching_text(assistant)
        except AssistantError:
            continue
        size = len(user.encode()) + len(assistant.encode())
        if size > remaining:
            break
        remaining -= size
        history[0:0] = [{"role": "user", "content": user}, {"role": "assistant", "content": assistant}]
    return history + [{"role": "user", "content": question}]


def configured_chat_model(config, testing):
    if testing and (fixed := config.get("ASSISTANT_CHAT_TEST_MODEL")) is not None:
        return fixed
    if config.get("ASSISTANT_CHAT_ENABLED") is not True:
        raise AssistantError("chat_disabled", "聊天模型尚未启用。可保留问题，稍后重试。", 503)
    endpoint, key, name = (config.get("ASSISTANT_CHAT_" + part, "") for part in ("API_ENDPOINT", "API_KEY", "MODEL"))
    try:
        url = urlsplit(endpoint)
        local = url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}
        valid = url.hostname and not (url.username or url.password or url.query or url.fragment)
        valid = valid and (url.port is None or url.port > 0)
    except ValueError:
        valid = False
    if not (key and name and valid and (url.scheme == "https" or local)):
        raise AssistantError("chat_unavailable", "聊天模型配置不完整。可保留问题，稍后重试。", 503)
    return endpoint, key, name


async def generate_answer(settings, inputs, timeout):
    async def run(model):
        agent = Agent(
            name="机器视觉课程助教", model=model,
            instructions="用中文回答机器视觉课程问题。先回答当前问题，再按需要解释。"
                         "没有实际材料或运行依据时，不编造引用、测量、工具执行或结果。"
                         "拒绝处理学生隐私、课程评审以及执行任意脚本的请求。",
            model_settings=ModelSettings(max_tokens=1200),
        )
        result = await Runner.run(agent, inputs, max_turns=1, run_config=RunConfig(tracing_disabled=True))
        return result.final_output

    async def call():
        if not isinstance(settings, tuple):
            return await run(settings)
        endpoint, key, name = settings
        async with AsyncOpenAI(base_url=endpoint, api_key=key, max_retries=0, timeout=timeout,
                               http_client=DefaultAsyncHttpxClient(follow_redirects=False, trust_env=False)) as client:
            return await run(OpenAIChatCompletionsModel(model=name, openai_client=client))

    result = await asyncio.wait_for(call(), timeout=timeout)
    if not isinstance(result, str) or not result.strip() or "\0" in result:
        raise ValueError("Missing or invalid model text")
    result.encode()
    return result.strip()
