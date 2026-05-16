"""Unit tests for ``dash.ibmi.session.assert_dash_write``.

These tests don't touch mapepire — they exercise the regex guard alone.
"""

import unittest

from dash.ibmi.session import DASH_LIB, SOURCE_LIB, assert_dash_write


class AssertDashWritePassingTests(unittest.TestCase):
    """Statements that must be accepted by the guard."""

    def test_create_view_in_dashwork_from_dashdata(self) -> None:
        assert_dash_write(
            "CREATE VIEW DASHWORK.X AS SELECT * FROM DASHDATA.CUSTOMERS"
        )

    def test_drop_qualified_in_dashwork(self) -> None:
        assert_dash_write("DROP TABLE DASHWORK.X")

    def test_create_or_replace_view_with_aggregate(self) -> None:
        assert_dash_write(
            "CREATE OR REPLACE VIEW DASHWORK.MONTHLY_MRR AS "
            "SELECT YEAR(START_DATE) AS Y, SUM(MRR) "
            "FROM DASHDATA.SUBSCRIPTIONS GROUP BY YEAR(START_DATE)"
        )

    def test_insert_into_dashwork_selecting_from_dashdata(self) -> None:
        assert_dash_write(
            "INSERT INTO DASHWORK.SUMMARY SELECT * FROM DASHDATA.CUSTOMERS"
        )

    def test_cte_then_insert_into_dashwork(self) -> None:
        assert_dash_write(
            "WITH src AS (SELECT * FROM DASHDATA.CUSTOMERS) "
            "INSERT INTO DASHWORK.X SELECT * FROM src"
        )

    def test_alter_table_in_dashwork(self) -> None:
        assert_dash_write("ALTER TABLE DASHWORK.SUMMARY ADD COLUMN NOTE VARCHAR(64)")

    def test_create_index_in_dashwork(self) -> None:
        assert_dash_write(
            "CREATE INDEX DASHWORK.IDX_SUMMARY_DATE ON DASHWORK.SUMMARY (REPORT_DATE)"
        )

    def test_case_insensitive_lower_case_dashwork(self) -> None:
        assert_dash_write("create view dashwork.x as select 1 from dashdata.customers")


class AssertDashWriteRejectingTests(unittest.TestCase):
    """Statements that must be rejected by the guard."""

    def _assert_rejects(self, sql: str) -> str:
        with self.assertRaises(ValueError) as ctx:
            assert_dash_write(sql)
        return str(ctx.exception)

    def test_select_is_rejected(self) -> None:
        msg = self._assert_rejects("SELECT * FROM DASHDATA.CUSTOMERS")
        self.assertIn("write statements", msg)

    def test_create_in_dashdata_is_rejected(self) -> None:
        msg = self._assert_rejects("CREATE TABLE DASHDATA.X (a INT)")
        self.assertIn(SOURCE_LIB, msg)

    def test_unqualified_drop_is_rejected(self) -> None:
        msg = self._assert_rejects("DROP TABLE X")
        self.assertIn(DASH_LIB, msg)

    def test_insert_into_dashdata_is_rejected(self) -> None:
        msg = self._assert_rejects("INSERT INTO DASHDATA.CUSTOMERS VALUES (1)")
        self.assertIn(SOURCE_LIB, msg)

    def test_delete_from_dashdata_is_rejected(self) -> None:
        msg = self._assert_rejects("DELETE FROM DASHDATA.CUSTOMERS WHERE 1=1")
        self.assertIn(SOURCE_LIB, msg)

    def test_update_dashdata_is_rejected(self) -> None:
        msg = self._assert_rejects(
            "UPDATE DASHDATA.CUSTOMERS SET STATUS='X' WHERE CUSTOMER_ID=1"
        )
        self.assertIn(SOURCE_LIB, msg)

    def test_truncate_unqualified_is_rejected(self) -> None:
        msg = self._assert_rejects("TRUNCATE TABLE X")
        self.assertIn(DASH_LIB, msg)

    def test_select_with_cte_is_rejected(self) -> None:
        # A CTE wrapping a SELECT is still a read — the leading WITH must
        # be followed by a write verb after the closing paren.
        msg = self._assert_rejects(
            "WITH src AS (SELECT * FROM DASHDATA.CUSTOMERS) SELECT * FROM src"
        )
        self.assertIn("write statements", msg)

    def test_empty_statement_is_rejected(self) -> None:
        self._assert_rejects("")

    def test_whitespace_only_statement_is_rejected(self) -> None:
        self._assert_rejects("   \n\t  ")

    def test_create_view_unqualified_is_rejected(self) -> None:
        # The view target itself must carry the DASHWORK prefix.
        msg = self._assert_rejects("CREATE VIEW X AS SELECT 1 FROM SYSIBM.SYSDUMMY1")
        self.assertIn(DASH_LIB, msg)


if __name__ == "__main__":
    unittest.main()
