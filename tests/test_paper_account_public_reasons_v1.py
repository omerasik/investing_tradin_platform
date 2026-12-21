"""The ledger's refusal reasons reach the operator console from a closed vocabulary only.

Regression for the CodeQL "information exposure through an exception" finding: the dashboard used
to echo ``str(error)`` of a ``PaperAccountError`` into a response. A reason is now a constant looked
up by the error text, so free text, paths or driver messages can never be returned.
"""

import re
import unittest
from pathlib import Path

from trade_platform import paper_account_v1
from trade_platform.account_policy_v1 import AccountContextV1, AccountKindV1, AccountPolicyV1
from trade_platform.paper_account_v1 import (
    POLICY_NOT_ACTIVE_CODE_V1,
    PUBLIC_BLOCK_CODES_V1,
    UNRECOGNISED_BLOCK_CODE_V1,
    PaperAccountError,
    public_block_reasons_v1,
)


class PublicBlockReasonTests(unittest.TestCase):
    def test_every_literal_refusal_the_module_raises_is_in_the_vocabulary(self) -> None:
        source = Path(paper_account_v1.__file__).read_text(encoding="utf-8")
        literals = set(re.findall(r'raise PaperAccountError\("([^"]+)"\)', source))
        self.assertGreaterEqual(len(literals), 12)
        self.assertEqual(literals - set(PUBLIC_BLOCK_CODES_V1), set(), "new refusal code not in the closed vocabulary")

    def test_recognised_codes_pass_through_unchanged(self) -> None:
        for code in PUBLIC_BLOCK_CODES_V1:
            self.assertEqual(public_block_reasons_v1(PaperAccountError(code)), [code])

    def test_free_text_is_never_echoed(self) -> None:
        for text in (
            "Traceback (most recent call last): File \"/srv/app/db.py\", line 9",
            "connection to server at 10.0.0.5 failed: password authentication failed for user tp",
            "psycopg.errors.UndefinedTable: relation \"secret_table\" does not exist",
            "account_not_registered: extra detail",
            "",
        ):
            reasons = public_block_reasons_v1(PaperAccountError(text))
            self.assertEqual(reasons, [UNRECOGNISED_BLOCK_CODE_V1], text)

    def test_policy_refusal_keeps_only_recognised_owner_decision_names(self) -> None:
        policy = AccountPolicyV1(AccountContextV1("acct-1", AccountKindV1.PERSONAL_PAPER, "Personal", "USD"), {}, None, None)
        unresolved = policy.unresolved
        self.assertTrue(unresolved)
        message = POLICY_NOT_ACTIVE_CODE_V1 + ":" + ",".join(unresolved)
        self.assertEqual(public_block_reasons_v1(PaperAccountError(message)), [message])
        injected = f"{POLICY_NOT_ACTIVE_CODE_V1}:{unresolved[0]},/etc/passwd,Traceback"
        self.assertEqual(
            public_block_reasons_v1(PaperAccountError(injected)), [f"{POLICY_NOT_ACTIVE_CODE_V1}:{unresolved[0]}"]
        )
        self.assertEqual(
            public_block_reasons_v1(PaperAccountError(f"{POLICY_NOT_ACTIVE_CODE_V1}:/etc/passwd")),
            [POLICY_NOT_ACTIVE_CODE_V1],
        )


if __name__ == "__main__":
    unittest.main()
