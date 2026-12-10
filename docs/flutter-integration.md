# Flutter Integration Contract

## Authentication

1. Register or log in.
2. Store the access/refresh tokens in platform secure storage, never SharedPreferences.
3. Add `Authorization: Bearer <access_token>` to protected calls.
4. On `401`, refresh once and retry once. If refresh fails, return to login.

Registration and the `/api/v1/users/me` profile endpoint support optional `gender` and `country`
fields. Phone numbers are not collected or returned.

## Recommended privacy-first screening flow

```text
Capture image → analyse on device → discard image → POST structured result → show result
```

Do not call `/images/screening` in the default production mode.

Example result request:

```json
{
  "status": "possible_misalignment",
  "deviation_type": "horizontal",
  "subtype": "esotropia",
  "affected_eye": "participant_right",
  "dx": 4.2,
  "dy": 0.8,
  "confidence": 0.91,
  "image_quality": "acceptable",
  "requires_professional_review": true,
  "algorithm_version": "mobile-1.0.0",
  "details": {
    "source": "on_device"
  }
}
```

Client states must explicitly handle `401`, `403`, `404`, `409`, `413`, `415`, `422`, `429`,
and `500`. Show a retry action for transient failures; do not duplicate result creation automatically
without adding an idempotency key in a future API revision.

