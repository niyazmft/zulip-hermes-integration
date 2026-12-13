"""Interactive picker I/O for the Zulip adapter (issues #192, #193).

``zulip.model_picker`` (L1) is the pure half of this concern: the token
scheme, the registries, pagination, the zform payloads and
:func:`parse_reply`. This module is the I/O half — sending the form,
deleting the one it replaces, routing a reply token to the family that
owns it, and running the host's switch callback.

The split is the one declared in ``model_picker``'s docstring: *"it builds
payloads and decides what a click means, and the adapter does the
sending."*

Layering: this module imports ``model_picker`` (L1), ``zulip_client`` (L0)
and ``logger`` (L0), so it sits at L2. It never imports ``zulip.adapter``;
the adapter is an opaque collaborator whose ``client``, ``_sdk_call``,
``_send_timeout``, ``_routed_topic``, ``_model_pickers``,
``_choice_pickers`` and ``_picker_initiators`` are read at call time, so an
instance patch of any of them still takes effect.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from gateway.platforms.base import SendResult

from . import model_picker
from .logger import mask_pii
from .zulip_client import parse_target as _parse_target

logger = logging.getLogger(__name__)

#: Bound on unconsumed initiators. A command that never renders a picker
#: (host error, client fallback) would otherwise leave one entry behind; the
#: old per-chat map was bounded by the number of chats, and the per-session
#: key needs its own cap.
MAX_PICKER_INITIATORS = 128


def _initiator_key(chat_id: Any, session_key: Any = "") -> str:
    """Key one initiator by chat *and* session when the host supplies one.

    A stream's chat id is the same across its topics, so a per-chat key let a
    second ``/model`` in another topic overwrite the first requester before
    the host rendered the first picker. The session key is what distinguishes
    those topics; when it is absent the old per-chat key is used unchanged.
    """
    chat = str(chat_id)
    session = str(session_key or "")
    return f"{chat}\x00{session}" if session else chat


def _pop_initiator(adapter: Any, chat_id: Any, session_key: Any = "") -> str:
    """Consume the initiator for this chat/session, with safe fallbacks.

    Exact (chat, session) first; then the legacy per-chat key (tests and hosts
    that record no session); then the base chat id for a rotated DM session
    (``dm:…:session:N``), whose initiating message stored the base id.
    """
    store = adapter._picker_initiators
    initiator = store.pop(_initiator_key(chat_id, session_key), "")
    if not initiator:
        initiator = store.pop(str(chat_id), "")
    if not initiator:
        base = str(chat_id).split(":session:", 1)[0]
        if base != str(chat_id):
            initiator = store.pop(base, "")
    return initiator


def providers_for_picker_available() -> bool:
    """Whether this host exposes the picker provider listing.

    Guarded per repo convention: a host without ``hermes_cli.model_switch_providers``
    must degrade to the text path rather than fail to import the plugin.
    """
    try:
        from hermes_cli.model_switch_providers import list_picker_providers  # noqa: F401
    except Exception:
        return False
    return True


def _picker_request(chat_id: str, topic: Optional[str]) -> Optional[dict]:
    """Send request for a picker form, or None when the route is unusable."""
    try:
        target = _parse_target(chat_id)
    except Exception:
        logger.warning("zulip model picker: unparseable target")
        return None
    if target["type"] == "dm":
        return {"type": "private", "to": target["user_ids"]}
    return {"type": "stream", "to": target["stream_id"], "topic": topic or "general"}


async def _send_picker_form(
    adapter: Any, state: model_picker.PickerState, heading: str, widget: str
) -> Optional[int]:
    """Post one form message, deleting the one it replaces.

    A rendered zform widget REPLACES its message body, so the heading is also
    sent as the body: widget-less clients read it there, and the widget's own
    header carries it where the buttons render.
    """
    request = _picker_request(state.chat_id, state.topic)
    if request is None:
        return None
    previous = state.message_id
    try:
        result = await adapter._sdk_call(
            adapter.client.send_message,
            {**request, "content": heading, "widget_content": widget},
            timeout=adapter._send_timeout,
        )
    except Exception as e:
        logger.warning("zulip model picker send failed: %s", mask_pii(str(e)))
        return None
    if not isinstance(result, dict) or result.get("result") != "success":
        logger.warning("zulip model picker send refused: %s", mask_pii(str(result)))
        return None
    try:
        message_id = int(result.get("id"))
    except (TypeError, ValueError):
        return None
    state.message_id = message_id
    if previous is not None and int(previous) != message_id:
        # zform cannot be edited in place (``update_message`` only changes the
        # body), so a page turn is delete-and-repost. Best-effort: a refused
        # delete leaves one inert old form, never a broken turn.
        try:
            await adapter.delete_message(int(previous))
        except Exception:
            logger.debug(
                "zulip model picker: could not delete the previous form",
                exc_info=True,
            )
    return message_id


async def _picker_notice(adapter: Any, state: model_picker.PickerState, text: str) -> None:
    """Post one short line to the picker's route (expiry, refusal, cancel)."""
    request = _picker_request(state.chat_id, state.topic)
    if request is None:
        return
    try:
        await adapter._sdk_call(
            adapter.client.send_message,
            {**request, "content": text},
            timeout=adapter._send_timeout,
        )
    except Exception:
        logger.debug("zulip model picker notice failed", exc_info=True)


async def _picker_notice_for_chat(adapter: Any, chat_id: str, text: str) -> None:
    """Send a notice when there is no live picker left to route through."""
    request = _picker_request(chat_id, None)
    if request is None:
        return
    try:
        await adapter._sdk_call(
            adapter.client.send_message,
            {**request, "content": text},
            timeout=adapter._send_timeout,
        )
    except Exception:
        logger.debug("zulip model picker notice failed", exc_info=True)


async def send_model_picker(
    adapter: Any,
    chat_id: str,
    providers: list,
    current_model: str,
    current_provider: str,
    session_key: str,
    on_model_selected: Any,
    metadata: Any = None,
) -> SendResult:
    """Gateway hook for bare ``/model``: render the picker as zform buttons.

    ``providers`` is the gateway's own listing — nothing is hard-coded here.
    A failure returns ``success=False`` so the gateway posts its native text
    listing instead of leaving the user with nothing.
    """
    if not providers:
        return SendResult(success=False, message_id="")
    # The host's hook carries no sender, so the initiator is recorded when the
    # bare ``/model`` message passed through inbound (``note_picker_initiator``).
    # When nothing was recorded the first click binds it instead — still one
    # owner, still single-use, and never worse than an open form.
    initiator = _pop_initiator(adapter, chat_id, session_key)
    topic = None
    try:
        target = _parse_target(chat_id)
        if target["type"] == "stream":
            topic = adapter._routed_topic(target["stream_id"], metadata)
    except Exception:
        topic = None
    state = adapter._model_pickers.open(
        chat_id=chat_id,
        initiator=str(initiator),
        session_key=str(session_key or ""),
        providers=list(providers),
        current_model=str(current_model or ""),
        current_provider=str(current_provider or ""),
        on_model_selected=on_model_selected,
        metadata=metadata,
        topic=topic,
    )
    heading, widget = model_picker.render_providers(state, 0)
    message_id = await _send_picker_form(adapter, state, heading, widget)
    if message_id is None:
        adapter._model_pickers.pop(state.token)
        return SendResult(success=False, message_id="")
    return SendResult(success=True, message_id=str(message_id))


async def send_choice_picker(
    adapter: Any,
    chat_id: str,
    title: str,
    choices: list,
    session_key: str,
    on_choice_selected: Any,
    metadata: Any = None,
) -> SendResult:
    """Gateway hook: one-tap buttons for a finite choice list (#193).

    Returns ``success=False`` when nothing was sent, which is what makes the
    gateway keep its own text status card — this hook deliberately has no
    custom text fallback of its own.
    """
    if not choices:
        return SendResult(success=False, message_id="")
    topic = None
    try:
        target = _parse_target(chat_id)
        if target["type"] == "stream":
            topic = adapter._routed_topic(target["stream_id"], metadata)
    except Exception:
        topic = None
    state = adapter._choice_pickers.open(
        chat_id=chat_id,
        initiator=_pop_initiator(adapter, chat_id, session_key),
        title=str(title or ""),
        choices=list(choices),
        session_key=str(session_key or ""),
        on_choice_selected=on_choice_selected,
        metadata=metadata,
        topic=topic,
    )
    heading, widget = model_picker.render_choices(state, 0)
    message_id = await _send_picker_form(adapter, state, heading, widget)
    if message_id is None:
        adapter._choice_pickers.pop(state.token)
        return SendResult(success=False, message_id="")
    return SendResult(success=True, message_id=str(message_id))


async def handle_picker_reply(
    adapter: Any, content: str, sender_id: Any, chat_id: str
) -> bool:
    """Route one picker token to the family that owns it.

    Both families share the inbound interception point, and a token that
    names no live picker in either registry is still consumed and answered:
    a ``cg:`` string leaking into the conversation as chat is the failure
    this exists to prevent.
    """
    parsed = model_picker.parse_reply(content)
    if parsed is None:
        return False
    _token, action = parsed
    if action.kind in ("choices", "choose"):
        return await _handle_choice_reply(adapter, parsed, sender_id, chat_id)
    return await handle_model_picker_reply(adapter, content, sender_id, chat_id)


async def _handle_choice_reply(
    adapter: Any,
    parsed: tuple[str, model_picker.PickerAction],
    sender_id: Any,
    chat_id: str,
) -> bool:
    """Apply one flat-picker click: page turn, selection, or cancel."""
    token, action = parsed
    state = adapter._choice_pickers.peek(token)
    if state is None:
        await _picker_notice_for_chat(adapter, chat_id, model_picker.EXPIRED_NOTICE)
        return True

    clicker = str(sender_id or "")
    if not state.initiator:
        # Nothing recorded: bind to the first person to engage. Single-use
        # and short-lived, so this is a fallback, not the rule.
        state.initiator = clicker
    elif clicker and clicker != state.initiator:
        await _picker_notice(adapter, state, model_picker.NOT_YOURS_NOTICE)
        return True

    if action.kind == "choices":
        heading, widget = model_picker.render_choices(state, action.page)
        await _send_picker_form(adapter, state, heading, widget)
        return True

    value = state.value(action.model_index)
    adapter._choice_pickers.pop(token)
    if value is None:
        await _picker_notice(adapter, state, model_picker.EXPIRED_NOTICE)
        return True
    if state.message_id is not None:
        try:
            await adapter.delete_message(int(state.message_id))
        except Exception:
            logger.debug(
                "zulip choice picker: could not delete the used form", exc_info=True
            )
    text = ""
    if state.on_choice_selected is not None:
        try:
            text = str(await state.on_choice_selected(state.chat_id, value) or "")
        except Exception as e:
            logger.warning("zulip choice picker apply failed: %s", mask_pii(str(e)))
            text = "Could not apply that choice — run the command again."
    if text:
        await _picker_notice(adapter, state, text)
    return True


def note_picker_initiator(
    adapter: Any, chat_id: str, sender_id: Any, session_key: str = ""
) -> None:
    """Remember who asked for a picker the host is about to render.

    The picker hooks receive the chat and the providers but no sender, so the
    identity is captured where it does exist — on the inbound ``/model`` (or
    ``/reasoning`` / ``/fast``) message — and consumed here. The session key
    separates topics in one stream and rotated DM sessions; without it the
    entry is keyed by chat alone, as before. Bounded: an entry nobody consumes
    is evicted once :data:`MAX_PICKER_INITIATORS` accumulate.
    """
    if chat_id and sender_id not in (None, ""):
        store = adapter._picker_initiators
        store[_initiator_key(chat_id, session_key)] = str(sender_id)
        while len(store) > MAX_PICKER_INITIATORS:
            store.pop(next(iter(store)))


async def handle_model_picker_reply(
    adapter: Any,
    content: str,
    sender_id: Any,
    chat_id: str,
) -> bool:
    """Handle one picker reply token. Returns whether it was consumed.

    Consumed means the message is ours and must not reach the agent: a
    selection, a page turn, a cancel, or a refusal. A token that names no
    live picker still gets answered (expired pickers must say so in place)
    and is still consumed — the alternative is a ``mm:`` string leaking into
    the conversation as chat.
    """
    parsed = model_picker.parse_reply(content)
    if parsed is None:
        return False
    token, action = parsed
    state = adapter._model_pickers.peek(token)
    if state is None:
        await _picker_notice_for_chat(adapter, chat_id, model_picker.EXPIRED_NOTICE)
        return True

    clicker = str(sender_id or "")
    if not state.initiator:
        # Nothing recorded (a picker the host opened outside a message): bind
        # it to the first person to engage. Single-use and short-lived, so
        # this is a fallback, not the rule.
        state.initiator = clicker
    elif clicker and clicker != state.initiator:
        await _picker_notice(adapter, state, model_picker.NOT_YOURS_NOTICE)
        return True

    if action.kind == "cancel":
        adapter._model_pickers.pop(token)
        await _picker_notice(adapter, state, model_picker.CANCELLED_NOTICE)
        return True

    if action.kind == "providers":
        heading, widget = model_picker.render_providers(state, action.page)
        await _send_picker_form(adapter, state, heading, widget)
        return True

    if action.kind == "models":
        heading, widget = model_picker.render_models(
            state, action.provider_index, action.page
        )
        await _send_picker_form(adapter, state, heading, widget)
        return True

    # A selection: single-use, so consume before the switch runs.
    chosen = state.model(action.provider_index, action.model_index)
    adapter._model_pickers.pop(token)
    if chosen is None:
        await _picker_notice(adapter, state, model_picker.EXPIRED_NOTICE)
        return True
    model_id, provider_slug = chosen
    if state.message_id is not None:
        # The form has done its job; leaving it clickable would be a second
        # switch from a dead picker.
        try:
            await adapter.delete_message(int(state.message_id))
        except Exception:
            logger.debug("zulip model picker: could not delete the used form", exc_info=True)
    text = ""
    if state.on_model_selected is not None:
        try:
            text = str(
                await state.on_model_selected(state.chat_id, model_id, provider_slug)
                or ""
            )
        except Exception as e:
            logger.warning("zulip model picker switch failed: %s", mask_pii(str(e)))
            text = "Could not switch the model — run `/model` again."
    if text:
        await _picker_notice(adapter, state, text)
    return True


async def _picker_providers() -> list:
    """The gateway's provider listing, off the loop, or [] when unavailable."""
    from hermes_cli.model_switch_providers import list_picker_providers

    return await asyncio.to_thread(
        list_picker_providers,
        max_models=50,
        include_moa=True,
        non_blocking_catalogs=True,
        probe_custom_providers=False,
    )


async def handle_pick_model_command(
    adapter: Any,
    content: str,
    chat_id: str,
    sender_id: Any,
    metadata: Any = None,
) -> bool:
    """``/pick-model [provider]``: the same picker without the host's hook.

    Returns whether the command was handled. The provider list comes from the
    gateway (guarded import); when it is unavailable, or the widget cannot be
    sent, an actionable text list is posted instead so the command never
    leaves the user with nothing.
    """
    if not providers_for_picker_available():
        # No listing on this host: still a command, so say where to go rather
        # than letting ``/pick-model`` fall through to the agent as chat.
        await _picker_notice_for_chat(
            adapter,
            chat_id,
            "This host does not expose a model listing — use `/model` instead.",
        )
        return True

    argument = content.strip()[len("/pick-model") :].strip()
    try:
        providers = await _picker_providers()
    except Exception as e:
        logger.warning("zulip /pick-model listing failed: %s", mask_pii(str(e)))
        providers = []
    if not providers:
        await _picker_notice_for_chat(
            adapter, chat_id, "No authenticated providers found — run `/model` instead."
        )
        return True

    state = adapter._model_pickers.open(
        chat_id=chat_id,
        initiator=str(sender_id or ""),
        session_key="",
        providers=providers,
        current_model=str(getattr(adapter, "_model_name", "") or ""),
        current_provider="",
        metadata=metadata,
    )
    start_at = 0
    if argument:
        wanted = argument.lower()
        for index, provider in enumerate(providers):
            if wanted in (
                str(provider.get("slug") or "").lower(),
                str(provider.get("name") or "").lower(),
            ):
                start_at = index
                break
        else:
            await _picker_notice(
                adapter,
                state,
                "No provider matching `"
                + " ".join(str(argument or "").replace("`", "'").split())
                + "` — showing all providers.",
            )

    if argument and start_at:
        heading, widget = model_picker.render_models(state, start_at, 0)
    else:
        heading, widget = model_picker.render_providers(state, 0)
    if await _send_picker_form(adapter, state, heading, widget) is None:
        # Widget-less path: an actionable text list, then drop the picker.
        adapter._model_pickers.pop(state.token)
        await _picker_notice(adapter, state, model_picker.render_text_listing(state))
    return True
