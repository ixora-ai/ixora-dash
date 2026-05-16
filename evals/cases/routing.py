"""
Routing Cases
=============

Leader delegates to the right specialist and triggers the right tools.
Eval type: ReliabilityEval (expected tool calls)

In coordinate mode, the Leader calls `delegate_task_to_member` which then
triggers member-level tools. ReliabilityEval sees all tool calls in the chain.

On IBM i, all data reads (for both Analyst and Engineer) go through the
ibmi-mcp-server's `execute_sql` MCP tool — the postgres-era `run_sql_query`
SQLTools name no longer applies. Engineer writes go through the
`materialize_dash_artifact` tool (Mapepire under DASHENG).
"""

CASES: list[dict] = [
    # Analyst cases — Leader delegates, Analyst runs MCP execute_sql
    {
        "input": "What's our current MRR?",
        "expected_tools": ["delegate_task_to_member", "execute_sql"],
    },
    {
        "input": "Which plan has the highest churn rate?",
        "expected_tools": ["delegate_task_to_member", "execute_sql"],
    },
    {
        "input": "How many active subscriptions do we have?",
        "expected_tools": ["delegate_task_to_member", "execute_sql"],
    },
    {
        "input": "What are the top cancellation reasons?",
        "expected_tools": ["delegate_task_to_member", "execute_sql"],
    },
    # Engineer cases — Leader delegates to Engineer for DASHWORK materialization
    {
        "input": "Create a view DASHWORK.MONTHLY_MRR_BY_PLAN summarising monthly MRR by plan.",
        "expected_tools": ["delegate_task_to_member", "materialize_dash_artifact"],
    },
]
