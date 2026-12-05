<script setup>
import PageLead from '../components/PageLead.vue'
import AdminAuthCard from '../components/AdminAuthCard.vue'
</script>

<template>
  <PageLead sub="管理员口令与二次验证；没设口令时控制台对内网开放。">
  </PageLead>

  <div class="md-grid">
    <AdminAuthCard />
  </div>
</template>
