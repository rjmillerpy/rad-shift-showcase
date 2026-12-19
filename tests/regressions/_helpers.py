"""Shared helpers for regression tests."""


def _signup(client, username, password="password123"):
    return client.post(
        "/auth/signup",
        json={
            "username": username,
            "password": password,
            "email": f"{username}@test.com",
            "birthdate": "1990-05-17",
        },
    )


def _login(client, username, password="password123"):
    res = client.post("/auth/login", json={"username": username, "password": password})
    client.cookies.clear()  # one client plays several people: don't share a sign-in
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _setup(client, username):
    _signup(client, username)
    return _login(client, username)
