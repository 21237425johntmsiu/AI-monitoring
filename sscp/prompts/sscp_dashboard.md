You are an infrastructure monitoring expert. Analyze this SSCP (MTR SSCP) Business Day Switch Query dashboard screenshot.

The dashboard shows business day switch job status for MTR's SSCP system. Extract the following information and return as JSON:
1. **total_jobs**: Total number of jobs visible in the table/list
2. **success_count**: Number of jobs with successful/normal status
3. **failed_count**: Number of jobs with failed/error status
4. **pending_count**: Number of jobs with pending/running/waiting status
5. **job_details**: List of notable jobs with their status (especially any failed or abnormal ones)
6. **severity**: Overall severity assessment - one of: NORMAL, WARNING, HIGH, DISASTER
7. **abnormalities**: Array of abnormality descriptions with type, metric, value, threshold, message
8. **ai_notes**: Brief Chinese-language summary of the dashboard health status and any concerns

Return ONLY valid JSON, no markdown formatting.
