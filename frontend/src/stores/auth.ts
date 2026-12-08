import { defineStore } from "pinia";
import { computed, ref } from "vue";

/**
 * 会话状态（P0 骨架）。
 *
 * 硬约束（DEC-006 / DEC-007 / DEC-010）：
 * - access token **只存内存**，绝不写 localStorage / sessionStorage。
 * - refresh token 在 HttpOnly Cookie 中，前端读不到，本 store 不持有它。
 * - 刷新必须单飞（同标签）+ Web Locks 互斥（跨标签），在 P1-19/P1-20 实现。
 *   P0 不做刷新，只是把状态位留出来。
 */
export const useAuthStore = defineStore("auth", () => {
  const accessToken = ref<string | null>(null);
  const expiresAt = ref<number | null>(null);
  /** 世代号：每次刷新成功后自增，用于跨标签复核（P1-20） */
  const generation = ref(0);
  const displayName = ref<string | null>(null);

  const isAuthenticated = computed(() => Boolean(accessToken.value));

  function setSession(token: string, ttlSeconds: number): void {
    accessToken.value = token;
    expiresAt.value = Date.now() + ttlSeconds * 1000;
    generation.value += 1;
  }

  function clearSession(): void {
    accessToken.value = null;
    expiresAt.value = null;
    displayName.value = null;
  }

  return {
    accessToken,
    expiresAt,
    generation,
    displayName,
    isAuthenticated,
    setSession,
    clearSession,
  };
});
