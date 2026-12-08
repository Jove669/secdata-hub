<script setup lang="ts">
/**
 * 登录页占位（P0）。
 * 真实登录在 P1-16 实现：POST /auth/login → access 存内存、refresh 走 Set-Cookie。
 * 这里刻意不发请求，避免出现"看起来能登录"的假象。
 */
import { useRouter } from "vue-router";

const router = useRouter();
</script>

<template>
  <div class="login-wrap">
    <el-card class="login-card">
      <template #header>
        <div class="login-title">SecData Hub</div>
      </template>
      <el-alert
        type="info"
        :closable="false"
        show-icon
        title="登录功能尚未实现（P0 工程骨架）"
        description="认证接口在 P1 实现。当前页面仅用于验证前端工程可运行。"
      />
      <div class="login-actions">
        <el-button type="primary" disabled>登录（未实现）</el-button>
        <el-button text @click="router.push('/')">返回占位首页</el-button>
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.login-wrap {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  background: var(--el-bg-color-page);
}
.login-card {
  width: 420px;
}
.login-title {
  font-size: 16px;
  font-weight: 500;
}
.login-actions {
  display: flex;
  gap: 8px;
  margin-top: 16px;
}
</style>
