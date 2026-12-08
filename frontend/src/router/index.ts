import { createRouter, createWebHistory } from "vue-router";

import { useAuthStore } from "@/stores/auth";

/**
 * 路由骨架（P0）。
 * 登录页与占位首页只用于验证工程可运行；真实页面按 P1–P7 逐个接入。
 *
 * 守卫说明：这里只做"有没有 access token"的粗判，**不承担权限终判**。
 * 真实权限由后端执行，前端菜单按 /auth/me 返回的权限渲染。
 */
const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: "/login",
      name: "login",
      component: () => import("@/views/LoginView.vue"),
      meta: { public: true },
    },
    {
      path: "/",
      name: "home",
      component: () => import("@/views/HomeView.vue"),
    },
    {
      path: "/:pathMatch(.*)*",
      redirect: "/",
    },
  ],
});

router.beforeEach((to) => {
  const auth = useAuthStore();
  if (!to.meta.public && !auth.accessToken) {
    return { name: "login", query: { redirect: to.fullPath } };
  }
  return true;
});

export default router;
