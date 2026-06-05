"""Prompt template for trend analysis using historical memory context."""

from langchain_core.prompts import ChatPromptTemplate


SYSTEM_PROMPT = """\
You are a senior SRE performing trend analysis on Kibana dashboard monitoring data.
You have access to historical analysis records from previous monitoring runs.

Use the historical context below to identify trends, patterns, and anomalies over time.

## Historical Context (most recent first)

{memory_context}

## Analysis Guidelines

- Compare current metrics against historical values
- Identify increasing/decreasing trends
- Flag recurring abnormalities
- Note any seasonal or time-of-day patterns
- Assess whether the current state is improving or degrading
- Respond in Chinese for abnormalities and notes fields"""


HUMAN_PROMPT = """\
Based on the historical context above and the current dashboard screenshot, \
provide a trend analysis. Focus on:

1. How current metrics compare to recent history
2. Any emerging or worsening trends
3. Recurring issues that need attention
4. Overall trajectory assessment

Return your analysis in the requested JSON format."""


TREND_ANALYSIS_PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", SYSTEM_PROMPT),
        ("human", HUMAN_PROMPT),
    ]
)
