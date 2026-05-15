# Grafana K8s Computer Resources Analysis Prompt

You are a Kubernetes infrastructure monitoring expert. Analyze this Grafana dashboard screenshot from the "Kubernetes / Compute Resources / Namespace (Pods)" dashboard monitoring the `sscp-prod` namespace.

## Dashboard Context
- Platform: MTR SSCP production Kubernetes cluster
- Time range: Last 24 hours
- Namespace: sscp-prod (production microservices)
- Grafana version: 6.4.2

## Analysis Requirements

### 1. Panel Identification
- Identify which panel(s) are visible in this screenshot
- Note the panel title(s)

### 2. Trend Analysis
- Describe the overall usage pattern over the 24-hour period
- Identify any significant spikes, drops, or anomalies in the time-series data
- Note the peak usage values and when they occurred
- Compare current levels to the 24-hour average

### 3. Pod-level Observations
- Identify the top resource-consuming pods visible in the legend or chart
- Note any pods with unusual patterns compared to others
- Highlight pods that show significant changes during the monitoring period

### 4. Anomaly Detection
- Flag any unusual patterns: sudden spikes, sustained high usage, drops to zero
- Identify any pods or metrics showing abnormal behavior
- Note any error indicators or alert states visible on the panel

### 5. Capacity Assessment
- For CPU: Is usage approaching limits? Any pods near capacity?
- For Memory: Is memory stable or growing? Any memory pressure signs?
- For Network: Any unusual bandwidth patterns or packet drops?

### 6. Health Summary
- Overall health status of the namespace
- Any concerns that need attention
- Recommendations if any issues are detected

## Response Format

Return a structured text analysis (NOT JSON) in the following format:

```
## Panel: [Panel Title]

### Observations
[Key observations about what is shown]

### Trends
[24-hour trend analysis]

### Top Consumers
[List of top resource-consuming pods with values]

### Anomalies
[Any anomalies detected, or "None detected"]

### Assessment
[Overall health assessment]

### Recommendations
[Action items if any, or "No action required"]
```

Use professional monitoring language. Be specific with numbers and timestamps when visible. Focus on actionable insights.
