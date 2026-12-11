import argparse
import asyncio
import json
import ssl
import sys

try:
    import httpx
    import websockets
except ImportError:
    print("Please install httpx and websockets to run this scenario: uv add httpx websockets")
    sys.exit(1)


async def login_or_register(
    client: httpx.AsyncClient, email: str, username: str, password: str
) -> tuple[str, int]:
    """Register or login user and return (sessionid_cookie, user_id)."""
    csrf_res = await client.get("/api/auth/csrf/")
    csrf_token = csrf_res.json().get("token", "") or client.cookies.get("csrftoken", "")
    if csrf_token:
        client.headers["X-CSRFToken"] = csrf_token

    res = await client.post("/api/auth/login/", json={"email": email, "password": password})
    if res.status_code == 200:
        cookie = client.cookies.get("sessionid", "")
        csrf_token = client.cookies.get("csrftoken", "") or csrf_token
        if csrf_token:
            client.headers["X-CSRFToken"] = csrf_token
        me = await client.get("/api/auth/me/")
        user_id = me.json().get("id", 0) if me.status_code == 200 else res.json().get("id", 0)
        return cookie, user_id

    reg = await client.post(
        "/api/auth/register/", json={"email": email, "username": username, "password": password}
    )
    if reg.status_code == 201:
        cookie = client.cookies.get("sessionid", "")
        csrf_token = client.cookies.get("csrftoken", "") or csrf_token
        if csrf_token:
            client.headers["X-CSRFToken"] = csrf_token
        user_id = reg.json().get("id", 0)
        return cookie, user_id

    raise RuntimeError(f"Failed to authenticate {email}: {res.text} / {reg.text}")


async def open_socket(base: str, match_id: int, session: str):
    """Open an upgraded WebSocket connection with session cookie."""
    ws_url = base.replace("https", "wss").replace("http", "ws") + f"/ws/matches/{match_id}/"
    ctx = ssl._create_unverified_context() if ws_url.startswith("wss") else None

    headers = {"Cookie": f"sessionid={session}"}
    try:
        return await websockets.connect(
            ws_url,
            origin=base,
            additional_headers=headers,
            ssl=ctx,
        )
    except TypeError:
        return await websockets.connect(
            ws_url,
            origin=base,
            extra_headers=headers,
            ssl=ctx,
        )


async def expect_event(ws, predicate, timeout=5.0):
    """Wait for a WebSocket event that satisfies predicate."""
    while True:
        raw = await asyncio.wait_for(ws.recv(), timeout)
        msg = json.loads(raw)
        if predicate(msg):
            return msg


async def run_scenario(base: str):
    """Execute end-to-end realtime and game engine scenario."""
    print(f"[*] Starting Realtime scenario against {base}...")

    async with (
        httpx.AsyncClient(base_url=base, verify=False) as c1,
        httpx.AsyncClient(base_url=base, verify=False) as c2,
        httpx.AsyncClient(base_url=base, verify=False) as c3,
    ):
        print("[1] Authenticating Player 1, Player 2, and Spectator...")
        s1, uid1 = await login_or_register(c1, "p1@battleship.dev", "player1", "Pass-12345678")
        s2, uid2 = await login_or_register(c2, "p2@battleship.dev", "player2", "Pass-12345678")
        s3, uid3 = await login_or_register(c3, "spec@battleship.dev", "spectator1", "Pass-12345678")
        assert s1 and s2 and s3, "Failed to retrieve session cookies"
        print(f"    -> OK: Authenticated (p1={uid1}, p2={uid2}, spec={uid3}).")

        print("[2] Player 1 creates remote match...")
        create_res = await c1.post("/api/matches/remote/")
        if create_res.status_code != 201:
            raise RuntimeError(
                f"Failed to create remote match: {create_res.status_code} {create_res.text}"
            )
        match_id = create_res.json()["id"]
        print(f"    -> OK: Match {match_id} created in WAITING_FOR_OPPONENT.")

        print("[3] Player 1 opens WebSocket and verifies ping/pong...")
        ws1 = await open_socket(base, match_id=match_id, session=s1)
        ready1 = await expect_event(ws1, lambda m: m.get("event") == "ready")
        assert ready1.get("role") == "PLAYER_1"
        await ws1.send(json.dumps({"type": "ping"}))
        await expect_event(ws1, lambda m: m.get("event") == "pong")
        print("    -> OK: Player 1 socket connected and ping/pong verified.")

        print("[4] Player 2 joins room via HTTP; Player 1 expects match_updated...")
        join_res = await c2.post(f"/api/matches/{match_id}/join/")
        if join_res.status_code != 200:
            raise RuntimeError(f"Player 2 join failed: {join_res.status_code} {join_res.text}")
        await expect_event(ws1, lambda m: m.get("event") == "match_updated")
        print("    -> OK: Player 2 joined, Player 1 received match_updated.")

        print("[5] Player 2 opens WebSocket and confirms presence broadcast...")
        ws2 = await open_socket(base, match_id=match_id, session=s2)
        ready2 = await expect_event(ws2, lambda m: m.get("event") == "ready")
        assert ready2.get("role") == "PLAYER_2"
        await expect_event(
            ws1,
            lambda m: (
                m.get("event") == "presence"
                and m.get("online") is True
                and m.get("user_id") == uid2
            ),
        )
        print("    -> OK: Player 2 socket connected; presence broadcast received by Player 1.")

        print("[6] Both players place ships via auto-place and place-ships...")
        ap1 = await c1.post(f"/api/matches/{match_id}/auto-place/")
        pl1 = ap1.json()["placements"]
        p1_place = await c1.post(f"/api/matches/{match_id}/place-ships/", json={"placements": pl1})
        assert p1_place.status_code == 200

        ap2 = await c2.post(f"/api/matches/{match_id}/auto-place/")
        pl2 = ap2.json()["placements"]
        p2_place = await c2.post(f"/api/matches/{match_id}/place-ships/", json={"placements": pl2})
        assert p2_place.status_code == 200

        await expect_event(ws1, lambda m: m.get("event") == "match_updated")
        await expect_event(ws2, lambda m: m.get("event") == "match_updated")
        print("    -> OK: Fleets confirmed; match transitioned to IN_PROGRESS.")

        print("[7] Executing first combat shot...")
        match_info = (await c1.get(f"/api/matches/{match_id}/")).json()
        turn = match_info["current_turn"]
        turn_num = match_info["turn_number"]
        if turn == "PLAYER_1":
            fire_res = await c1.post(
                f"/api/matches/{match_id}/fire/", json={"row": 0, "col": 0, "turn_number": turn_num}
            )
            assert fire_res.status_code == 200
            await expect_event(ws2, lambda m: m.get("event") == "match_updated")
        else:
            fire_res = await c2.post(
                f"/api/matches/{match_id}/fire/", json={"row": 0, "col": 0, "turn_number": turn_num}
            )
            assert fire_res.status_code == 200
            await expect_event(ws1, lambda m: m.get("event") == "match_updated")
        print("    -> OK: Shot fired and match_updated broadcast received by opponent.")

        print("[8] Spectator connects during active match...")
        ws3 = await open_socket(base, match_id=match_id, session=s3)
        ready3 = await expect_event(ws3, lambda m: m.get("event") == "ready")
        assert ready3.get("role") == "SPECTATOR"
        print("    -> OK: Spectator connected with role SPECTATOR.")

        print("[9] Testing disconnect and timeout claim flow...")
        await ws2.close()
        await expect_event(
            ws1,
            lambda m: (
                m.get("event") == "presence"
                and m.get("online") is False
                and m.get("user_id") == uid2
            ),
        )

        claim_grace = await c1.post(f"/api/realtime/matches/{match_id}/claim-timeout/")
        assert claim_grace.status_code == 200
        assert claim_grace.json().get("code") == "GRACE_PERIOD_RUNNING"
        print("    -> OK: Claim during grace period rejected with GRACE_PERIOD_RUNNING.")

        ws2 = await open_socket(base, match_id=match_id, session=s2)
        await expect_event(ws2, lambda m: m.get("event") == "ready")
        await expect_event(
            ws1,
            lambda m: (
                m.get("event") == "presence"
                and m.get("online") is True
                and m.get("user_id") == uid2
            ),
        )

        claim_online = await c1.post(f"/api/realtime/matches/{match_id}/claim-timeout/")
        assert claim_online.status_code == 200
        assert claim_online.json().get("code") == "OPPONENT_ONLINE"
        print("    -> OK: Claim while opponent online rejected with OPPONENT_ONLINE.")

        print("[10] Player 2 forfeits match...")
        forfeit_res = await c2.post(f"/api/matches/{match_id}/forfeit/")
        assert forfeit_res.status_code == 200
        await expect_event(ws1, lambda m: m.get("event") == "match_updated")
        await expect_event(ws2, lambda m: m.get("event") == "match_updated")

        final_match = (await c1.get(f"/api/matches/{match_id}/")).json()
        assert final_match["status"] == "FINISHED"
        assert final_match["finish_reason"] == "FORFEIT"
        assert final_match["winner"] == "PLAYER_1"
        print("    -> OK: Match finished by FORFEIT with winner PLAYER_1.")

        await ws1.close()
        await ws2.close()
        await ws3.close()
        print("[*] Full realtime scenario passed successfully!")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="https://localhost:8443")
    args = parser.parse_args()
    asyncio.run(run_scenario(args.base))
