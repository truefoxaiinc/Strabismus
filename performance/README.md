# Performance tests

Run a realistic authenticated API workload against a disposable environment:

```bash
python -m pip install -e '.[load]'
locust -f performance/locustfile.py --headless -u 20 -r 5 -t 60s \
  --host http://127.0.0.1:8000 --csv performance-results
```

The suite registers separate users, obtains bearer tokens, reads paginated history,
creates screening results, and probes health. Do not run it against production unless
you intentionally want synthetic users and results there.
