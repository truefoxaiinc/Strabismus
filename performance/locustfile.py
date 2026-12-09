import itertools

from locust import HttpUser, between, task

_user_ids = itertools.count(1)


class StrabismusApiUser(HttpUser):
    wait_time = between(0.2, 1.0)

    def on_start(self) -> None:
        sequence = next(_user_ids)
        self.email = f"load-user-{sequence}@example.com"
        # The disposable load environment trusts this synthetic address so
        # login throttling remains representative per virtual user.
        self.client.headers.update({"X-Forwarded-For": f"198.51.100.{sequence % 250 + 1}"})
        password = "LoadTestPass123!"
        self.client.post(
            "/api/v1/auth/register",
            json={"email": self.email, "password": password, "full_name": f"Load User {sequence}"},
        )
        login = self.client.post(
            "/api/v1/auth/login", json={"email": self.email, "password": password}
        )
        login.raise_for_status()
        self.client.headers.update({"Authorization": f"Bearer {login.json()['access_token']}"})

    @task(6)
    def read_history(self) -> None:
        with self.client.get("/api/v1/results?page=1&page_size=20", catch_response=True) as response:
            if response.status_code != 200:
                response.failure(f"history returned {response.status_code}")

    @task(2)
    def create_result(self) -> None:
        self.client.post(
            "/api/v1/results",
            json={
                "status": "orthotropic",
                "deviation_type": "none",
                "dx": 1.0,
                "dy": 1.0,
                "confidence": 0.95,
                "image_quality": "acceptable",
                "requires_professional_review": False,
                "algorithm_version": "load-test-1.0",
                "details": {"source": "automated_load_test"},
            },
        )

    @task(1)
    def health(self) -> None:
        self.client.get("/health")
