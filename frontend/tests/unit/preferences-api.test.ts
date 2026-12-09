import { afterEach, describe, expect, it, vi } from "vitest";
import {
  getAccountPreferences,
  savePreferencesRemote,
  syncPreferences,
  usePreferences,
} from "../../src/workspace/preferences";
import {
  clearSession,
  loginAccount,
  logoutAccount,
} from "../../src/workspace/session";

afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("account preferences sync contract (API-59/60)", () => {
  it("loads remote preferences, maps fields on PUT with CSRF, and resets revision on logout", async () => {
    const fetchMock = vi
      .fn()
      // 1. loginAccount -> POST /api/sessions
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            user: {
              id: "u_pref_1",
              username: "pref_user",
              nickname: "偏好测试",
              revision: 1,
            },
            csrfToken: "csrf_pref_1",
            idleTimeoutSeconds: 1800,
            absoluteTimeoutSeconds: 86400,
          }),
          { status: 200 },
        ),
      )
      // 2. explicit syncPreferences -> GET /api/preferences
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            revision: 0,
            learningMode: "focus",
            autoSprintDays: 5,
            preferredTaskMinutes: 45,
            theme: "dark",
            fontSize: 16,
          }),
          { status: 200 },
        ),
      )
      // 3. savePreferencesRemote -> PUT /api/preferences
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            revision: 1,
            learningMode: "sprint",
            autoSprintDays: 0,
            preferredTaskMinutes: 60,
            theme: "system",
            fontSize: 18,
          }),
          { status: 200 },
        ),
      )
      // 4. logoutAccount -> DELETE /api/sessions/current
      .mockResolvedValueOnce(new Response(null, { status: 204 }));

    vi.stubGlobal("fetch", fetchMock);

    await loginAccount({ username: "pref_user", password: "Password123!" });
    const remote = await syncPreferences();
    expect(remote?.theme).toBe("dark");

    const { preferences, revision, syncedUserId } = usePreferences();
    expect(preferences.value.appearance).toBe("dark");
    expect(preferences.value.fontSize).toBe(16);
    expect(preferences.value.sprintDays).toBe(5);
    expect(revision.value).toBe(0);

    const saved = await savePreferencesRemote({
      mode: "sprint",
      autoSprint: false,
      preferredTaskMinutes: 60,
      appearance: "system",
      fontSize: 18,
    });
    expect(saved?.revision).toBe(1);
    expect(revision.value).toBe(1);
    expect(preferences.value.autoSprint).toBe(false);

    const putCall = fetchMock.mock.calls.find(
      (call) => call[0] === "/api/preferences" && call[1]?.method === "PUT",
    );
    expect(putCall).toBeDefined();
    expect(new Headers(putCall?.[1].headers).get("X-CSRF-Token")).toBe(
      "csrf_pref_1",
    );
    expect(JSON.parse(putCall?.[1].body as string)).toEqual({
      revision: 0,
      learningMode: "sprint",
      autoSprintDays: 0,
      preferredTaskMinutes: 60,
      theme: "system",
      fontSize: 18,
    });

    await logoutAccount();
    expect(revision.value).toBe(0);
    expect(syncedUserId.value).toBeNull();
  });

  it("fetches /api/preferences via getAccountPreferences", async () => {
    const expected = {
      revision: 2,
      learningMode: "fragment",
      autoSprintDays: 3,
      preferredTaskMinutes: 30,
      theme: "light",
      fontSize: 15,
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(expected)));
    vi.stubGlobal("fetch", fetchMock);

    expect(await getAccountPreferences()).toEqual(expected);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/preferences",
      expect.objectContaining({ credentials: "same-origin" }),
    );
  });
});
