<template>
  <div class="workspace">
    <header class="header">
      <RouterLink class="brand" to="/">ExamPilot</RouterLink>
      <span>Engineering Bootstrap</span>
    </header>
    <main id="main-content"><slot /></main>
    <footer>工程初始化 · 业务模块由各负责人后续开发</footer>
  </div>
</template>
