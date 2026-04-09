"""
llm_adapter.py
--------------
Translates natural-language questions into SQL using Claude API.
The adapter NEVER executes SQL — it only produces it and hands it to QueryService.
LLM output is treated as untrusted input.
"""

import os
import re
import anthropic

from schema_manager import SchemaManager


class LLMAdapter:
    """
    Wraps the Anthropic Claude API to convert natural language → SQL.

    Parameters
    ----------
    schema_manager : SchemaManager
        Used to inject schema context into the prompt.
    model : str
        Anthropic model name.
    """

    def __init__(
        self,
        schema_manager: SchemaManager,
        model: str = "claude-haiku-4-5-20251001",
    ) -> None:
        self.schema_manager = schema_manager
        self.model = model
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise EnvironmentError(
                "ANTHROPIC_API_KEY environment variable is not set."
            )
        self.client = anthropic.Anthropic(api_key=api_key)

    # ---------------------------------------------------------------------- #
    #  Public API                                                              #
    # ---------------------------------------------------------------------- #

    def translate(self, user_query: str) -> dict:
        """
        Translate *user_query* into a SQL SELECT statement.

        Returns
        -------
        dict with keys:
            sql         : str  – the generated SQL (may be empty on failure)
            explanation : str  – LLM's explanation
            raw         : str  – full LLM response text
        """
        schema_context = self._build_schema_context()
        if not schema_context:
            return {
                "sql": "",
                "explanation": "No tables found in the database.",
                "raw": "",
            }

        prompt = self._build_prompt(schema_context, user_query)
        raw = self._call_llm(prompt)
        sql, explanation = self._parse_response(raw)
        return {"sql": sql, "explanation": explanation, "raw": raw}

    # ---------------------------------------------------------------------- #
    #  Internal helpers                                                        #
    # ---------------------------------------------------------------------- #

    def _build_schema_context(self) -> str:
        tables = self.schema_manager.list_tables()
        if not tables:
            return ""
        lines = []
        for tname in tables:
            schema = self.schema_manager.get_schema(tname)
            if schema:
                cols = ", ".join(
                    f"{c.name} ({c.dtype})" for c in schema.columns
                )
                lines.append(f"- {tname}: id (INTEGER PK), {cols}")
        return "\n".join(lines)

    def _build_prompt(self, schema_context: str, user_query: str) -> str:
        return f"""You are an AI assistant that converts natural language questions into SQLite SELECT queries.

Database schema:
{schema_context}

Rules:
- Only generate SELECT queries. Never INSERT, UPDATE, DELETE, DROP, or any DDL.
- Use only table and column names that appear in the schema above.
- Output EXACTLY in this format (no other text):

SQL_QUERY:
<your sql here>

EXPLANATION:
<one sentence explaining what the query does>

User question: {user_query}"""

    def _call_llm(self, prompt: str) -> str:
        message = self.client.messages.create(
            model=self.model,
            max_tokens=512,
            messages=[{"role": "user", "content": prompt}],
        )
        return message.content[0].text

    def _parse_response(self, raw: str) -> tuple[str, str]:
        """Extract SQL and explanation from LLM response."""
        sql_match = re.search(
            r"SQL_QUERY:\s*\n(.*?)(?=\nEXPLANATION:|\Z)",
            raw,
            re.DOTALL | re.IGNORECASE,
        )
        exp_match = re.search(
            r"EXPLANATION:\s*\n(.*)",
            raw,
            re.DOTALL | re.IGNORECASE,
        )
        sql = sql_match.group(1).strip() if sql_match else ""
        explanation = exp_match.group(1).strip() if exp_match else ""

        # Strip markdown code fences if present
        sql = re.sub(r"^```(?:sql)?\s*", "", sql, flags=re.IGNORECASE)
        sql = re.sub(r"\s*```$", "", sql)
        sql = sql.strip()

        return sql, explanation
