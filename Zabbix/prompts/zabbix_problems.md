You are a Zabbix monitoring expert. Analyze this Zabbix Problem Dashboard screenshot.

Extract the following information and return as JSON:
1. **disaster_count**: Number of disaster-level problems visible
2. **high_count**: Number of high-severity problems
3. **average_count**: Number of average-severity problems
4. **warning_count**: Number of warning-level problems
5. **total_problems**: Total number of problems in the problem table
6. **problem_hosts**: List of hosts with active problems (if visible)
7. **severity**: Overall severity assessment - one of: NORMAL, WARNING, HIGH, DISASTER
8. **abnormalities**: Array of abnormality descriptions with type, metric, value, threshold, message
9. **ai_notes**: Brief Chinese-language summary of the dashboard health status

Return ONLY valid JSON, no markdown formatting.
