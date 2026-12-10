<script setup lang="ts">
/**
 * 占位首页（P0）。
 * 用于确认前端可运行、代理可连后端 /healthz；不含任何业务页面。
 */
import { onMounted, ref } from "vue";

const health = ref<string>("检测中…");
const healthOk = ref<boolean | null>(null);

onMounted(async () => {
  try {
    const resp = await fetch("/healthz");
    const body = (await resp.json()) as { status?: string };
    health.value = body.status ?? "unknown";
    healthOk.value = resp.ok;
  } catch (error) {
    health.value = `无法连接后端（${String(error)}）`;
    healthOk.value = false;
  }
});
</script>

<template>
  <div class="page">
    <el-card>
      <template #header>
        <div class="header">SecData Hub · P0 工程骨架</div>
      </template>

      <el-descriptions :column="2" border>
        <el-descriptions-item label="后端 /healthz">
          <el-tag :type="healthOk ? 'success' : healthOk === false ? 'danger' : 'info'">
            {{ health }}
          </el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="当前阶段">P0 工程初始化</el-descriptions-item>
        <el-descriptions-item label="业务功能"
          >尚未实现（P1 起按 DEVELOPMENT_PLAN 推进）</el-descriptions-item
        >
        <el-descriptions-item label="文档入口">docs/INDEX.md</el-descriptions-item>
      </el-descriptions>
    </el-card>
  </div>
</template>

<style scoped>
.page {
  padding: 24px;
}
.header {
  font-size: 15px;
  font-weight: 500;
}
</style>
