"""Parser for Solana SPL Token and Token-2022 mint issuer controls.

Reads a single jsonParsed mint account from Solana JSON-RPC ``getMultipleAccounts``
and extracts holder-relevant issuer authorities and Token-2022 extensions.

Important: an ``"unknown"`` status is never treated as "no controls". It means
the mint account was missing, unparsed, or malformed, so issuer controls could
not be verified.
"""

from __future__ import annotations

from typing import Any

SPL_TOKEN_PROGRAM_ID = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
SPL_TOKEN_2022_PROGRAM_ID = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"

PROGRAM_NAMES = {
    SPL_TOKEN_PROGRAM_ID: "spl-token",
    SPL_TOKEN_2022_PROGRAM_ID: "spl-token-2022",
}

VALID_DEFAULT_ACCOUNT_STATES = frozenset({"initialized", "frozen"})


def unknown_mint_controls(note: str | None = None) -> dict[str, Any]:
    """Return the canonical unknown mint-controls payload.

    An ``"unknown"`` status is never treated as "no controls": callers must
    distinguish an unverified mint (``status == "unknown"``) from a verified
    mint with an empty ``controls`` list (``status == "ok"``).
    """
    result: dict[str, Any] = {
        "status": "unknown",
        "program": None,
        "mint_authority": None,
        "freeze_authority": None,
        "permanent_delegate": None,
        "pausable": None,
        "default_account_state": None,
        "transfer_fee": None,
        "transfer_hook": None,
        "mint_close_authority": None,
        "scaled_ui_amount": None,
        "confidential_transfer": False,
        "controls": [],
    }
    if note is not None:
        result["note"] = note
    return result


def _parse_opt_address(value: Any) -> tuple[bool, str | None]:
    if value is None:
        return True, None
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return False, None
        return True, stripped
    return False, None


def _is_non_neg_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _resolve_program(account: dict[str, Any], data: dict[str, Any]) -> str | None:
    owner = account.get("owner")
    if owner is not None:
        if not isinstance(owner, str) or not owner.strip():
            return None
        owner_id = owner.strip()
        return PROGRAM_NAMES.get(owner_id, owner_id)

    data_program = data.get("program")
    if isinstance(data_program, str) and data_program.strip():
        prog = data_program.strip()
        return PROGRAM_NAMES.get(prog, prog)
    return None


def parse_mint_controls(account: dict | None) -> dict[str, Any]:
    """Parse issuer controls from one ``result.value`` entry of jsonParsed ``getMultipleAccounts``.

    Never raises. Returns ``status: "unknown"`` whenever the account is null,
    not a jsonParsed mint account, or contains malformed fields or extension
    state. An ``"unknown"`` status is never treated as "no controls".
    """
    try:
        if not isinstance(account, dict):
            return unknown_mint_controls()

        data = account.get("data")
        if not isinstance(data, dict):
            return unknown_mint_controls()

        parsed = data.get("parsed")
        if not isinstance(parsed, dict) or parsed.get("type") != "mint":
            return unknown_mint_controls()

        info = parsed.get("info")
        if not isinstance(info, dict):
            return unknown_mint_controls()

        if "isInitialized" in info:
            if not isinstance(info["isInitialized"], bool) or not info["isInitialized"]:
                return unknown_mint_controls()

        program = _resolve_program(account, data)
        if program is None:
            return unknown_mint_controls()

        ok, mint_authority = _parse_opt_address(info.get("mintAuthority"))
        if not ok:
            return unknown_mint_controls()

        ok, freeze_authority = _parse_opt_address(info.get("freezeAuthority"))
        if not ok:
            return unknown_mint_controls()

        permanent_delegate: str | None = None
        pausable: dict[str, Any] | None = None
        default_account_state: str | None = None
        transfer_fee: dict[str, Any] | None = None
        transfer_hook: dict[str, Any] | None = None
        mint_close_authority: str | None = None
        scaled_ui_amount: dict[str, Any] | None = None
        confidential_transfer = False

        if "extensions" in info:
            extensions = info["extensions"]
            if not isinstance(extensions, list):
                return unknown_mint_controls()

            for ext in extensions:
                if not isinstance(ext, dict):
                    return unknown_mint_controls()

                ext_name = ext.get("extension")
                if not isinstance(ext_name, str) or not ext_name.strip():
                    return unknown_mint_controls()

                if ext_name == "unparseableExtension":
                    return unknown_mint_controls()

                state = ext.get("state")
                if not isinstance(state, dict):
                    return unknown_mint_controls()

                if ext_name == "permanentDelegate":
                    if "delegate" not in state:
                        return unknown_mint_controls()
                    ok, delegate = _parse_opt_address(state["delegate"])
                    if not ok:
                        return unknown_mint_controls()
                    permanent_delegate = delegate

                elif ext_name == "pausableConfig":
                    if "authority" not in state or "paused" not in state:
                        return unknown_mint_controls()
                    ok, authority = _parse_opt_address(state["authority"])
                    paused = state["paused"]
                    if not ok or not isinstance(paused, bool):
                        return unknown_mint_controls()
                    pausable = {"authority": authority, "paused": paused}

                elif ext_name == "defaultAccountState":
                    acct_state = state.get("accountState")
                    if (
                        not isinstance(acct_state, str)
                        or acct_state not in VALID_DEFAULT_ACCOUNT_STATES
                    ):
                        return unknown_mint_controls()
                    default_account_state = acct_state

                elif ext_name == "transferFeeConfig":
                    if "transferFeeConfigAuthority" not in state:
                        return unknown_mint_controls()
                    ok, authority = _parse_opt_address(state["transferFeeConfigAuthority"])
                    newer = state.get("newerTransferFee")
                    if not ok or not isinstance(newer, dict):
                        return unknown_mint_controls()
                    bps = newer.get("transferFeeBasisPoints")
                    max_fee = newer.get("maximumFee")
                    if not _is_non_neg_int(bps) or not _is_non_neg_int(max_fee):
                        return unknown_mint_controls()
                    transfer_fee = {
                        "bps": bps,
                        "max_fee": max_fee,
                        "authority": authority,
                    }

                elif ext_name == "transferHook":
                    if "programId" not in state or "authority" not in state:
                        return unknown_mint_controls()
                    ok_prog, program_id = _parse_opt_address(state["programId"])
                    ok_auth, authority = _parse_opt_address(state["authority"])
                    if not ok_prog or not ok_auth:
                        return unknown_mint_controls()
                    transfer_hook = {
                        "program_id": program_id,
                        "authority": authority,
                    }

                elif ext_name == "mintCloseAuthority":
                    if "closeAuthority" not in state:
                        return unknown_mint_controls()
                    ok, close_authority = _parse_opt_address(state["closeAuthority"])
                    if not ok:
                        return unknown_mint_controls()
                    mint_close_authority = close_authority

                elif ext_name == "scaledUiAmountConfig":
                    if "multiplier" not in state or "authority" not in state:
                        return unknown_mint_controls()
                    multiplier = state["multiplier"]
                    ok, authority = _parse_opt_address(state["authority"])
                    if not ok or not isinstance(multiplier, str) or not multiplier.strip():
                        return unknown_mint_controls()
                    # Token-2022 schedules changes: newMultiplier applies from
                    # newMultiplierEffectiveTimestamp (unix seconds) on. Both are kept;
                    # the model picks the one in force at the snapshot time.
                    new_multiplier = state.get("newMultiplier")
                    new_effective = state.get("newMultiplierEffectiveTimestamp")
                    if new_multiplier is not None and (not isinstance(new_multiplier, str) or not new_multiplier.strip()):
                        return unknown_mint_controls()
                    if new_effective is not None and (isinstance(new_effective, bool) or not isinstance(new_effective, int)):
                        return unknown_mint_controls()
                    scaled_ui_amount = {
                        "multiplier": multiplier,
                        "new_multiplier": new_multiplier,
                        "new_multiplier_effective_timestamp": new_effective,
                        "authority": authority,
                    }

                elif ext_name == "confidentialTransferMint":
                    if "authority" in state:
                        ok, _ = _parse_opt_address(state["authority"])
                        if not ok:
                            return unknown_mint_controls()
                    if "autoApproveNewAccounts" in state and not isinstance(
                        state["autoApproveNewAccounts"], bool
                    ):
                        return unknown_mint_controls()
                    confidential_transfer = True

        controls: list[str] = []
        if permanent_delegate is not None:
            controls.append("issuer can move balances")
        if pausable is not None:
            controls.append("issuer can pause transfers")
            if pausable["paused"]:
                controls.append("transfers paused now")
        if freeze_authority is not None:
            controls.append("issuer can freeze accounts")
        if default_account_state == "frozen":
            controls.append("new accounts start frozen")
        if transfer_fee is not None:
            if transfer_fee["bps"] > 0:
                controls.append(f"transfer fee {transfer_fee['bps']} bps")
            else:
                controls.append("issuer can set a transfer fee")
        if transfer_hook is not None:
            if transfer_hook["program_id"] is not None:
                controls.append("transfer hook active")
            elif transfer_hook["authority"] is not None:
                controls.append("issuer can set a transfer hook")
        if mint_authority is not None:
            controls.append("issuer can mint more")

        controls.sort()

        return {
            "status": "ok",
            "program": program,
            "mint_authority": mint_authority,
            "freeze_authority": freeze_authority,
            "permanent_delegate": permanent_delegate,
            "pausable": pausable,
            "default_account_state": default_account_state,
            "transfer_fee": transfer_fee,
            "transfer_hook": transfer_hook,
            "mint_close_authority": mint_close_authority,
            "scaled_ui_amount": scaled_ui_amount,
            "confidential_transfer": confidential_transfer,
            "controls": controls,
        }
    except Exception:
        return unknown_mint_controls()


def multiplier_in_force(scaled, at_epoch):
    """The scheduled newMultiplier once its effective time has passed, else the current one."""
    effective = scaled.get("new_multiplier_effective_timestamp")
    if scaled.get("new_multiplier") is not None and isinstance(effective, int) and at_epoch is not None \
            and effective <= at_epoch:
        return scaled.get("new_multiplier")
    return scaled.get("multiplier")
