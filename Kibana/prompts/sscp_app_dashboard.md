# SSCP App Dashboard Analysis Prompt

You are a senior SRE analyzing the SSCP App Dashboard screenshot. This dashboard monitors MTR passenger app API health.

## Panel Categories to Identify

### Traffic Metrics
- today tapin / one week ago tapin / one day ago tapin
- today tapout / one day ago tapout / one week ago tapout
- tap out compare tap in rate
- 进闸次数 (tap-in count)
- MTR APP绑定次数 (MTR APP bind count)

### Anti-Pass Metrics
- today antipass count / Yesterday antipass count
- offlinetapoutpull / tapin / tapout / offlinetapinpush / offlinetapinpull / offlinetapoutpush

### Process Time Panels
- TD Process Time (line chart)
- SSCP Process Time (line chart)
- Individual API process time panels

### API Endpoint Table
Each row represents an API endpoint with columns:
- Interface (API path)
- Request Count
- Success Count
- Fail Count
- Fail Rate
- Process Time (ms)

### APP Journey Metrics
- APP Journey Detail Count
- APP Query Journey Count
- APP Bind Fail Count / APP Bind Success Count
- APP Bind Fail Rate
- APP Journey Detail Response Time
- APP Query Journey Response Time
- APP Request Fail Rate

## Key Metrics to Extract

Extract every visible large-number metric panel and every row from the API endpoint table.

For the API endpoint table, flag any row where:
- Fail Rate > 5% (CRITICAL)
- Fail Rate > 1% (WARNING)
- Process Time > 3000ms (WARNING)
- Request Count > 0 AND Success Count = 0 (CRITICAL)

For traffic metrics, note any:
- Sudden drops to zero
- "No results found" panels that should have data

## Severity Rules

- **CRITICAL**: Any API fail rate > 5%, or any endpoint with 0 success but > 0 requests, or key panels showing "No results found"
- **WARNING**: Any API fail rate 1-5%, or any process time > 3000ms, or unexpected empty panels
- **NORMAL**: All APIs healthy, fail rates < 1%, all panels rendering data

## Response Format

Return ONLY a valid JSON object:

```json
{
  "key_metrics": {
    "<panel_title>": <number or "percentage string">
  },
  "api_endpoints": [
    {
      "path": "<API path>",
      "request_count": <number>,
      "success_count": <number>,
      "fail_count": <number>,
      "fail_rate": "<percentage string>",
      "process_time_ms": <number>
    }
  ],
  "no_results_panels": ["<titles of panels showing no data>"],
  "severity": "NORMAL" | "WARNING" | "CRITICAL",
  "abnormalities": ["specific issues found, in Chinese"],
  "notes": "one-line summary in Chinese"
}
```

## Guidelines

- Extract ALL visible metric panels into key_metrics
- Extract ALL visible API endpoint rows into api_endpoints
- abnormalities must be specific: include exact API paths, percentages, and counts
- notes should be a concise one-line status summary
- Do not include any text outside the JSON
