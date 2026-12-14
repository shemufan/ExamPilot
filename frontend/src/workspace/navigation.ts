export const navigationGroups = [
  { title: "工作台", paths: ["/", "/plan"] },
  {
    title: "学习空间",
    paths: ["/courses", "/materials", "/learning", "/tutor"],
  },
  { title: "测评分析", paths: ["/assessment", "/progress"] },
] as const;

export const settingsSections = [
  {
    path: "/availability",
    label: "可用时间",
    description: "设置每周学习时段、每日上限和特殊日期",
  },
  {
    path: "/consents",
    label: "模型授权",
    description: "管理 AI 可以使用的课程资料和用途",
  },
  {
    path: "/preferences",
    label: "偏好设置",
    description: "调整学习模式、主题外观和阅读字号",
  },
  {
    path: "/health",
    label: "服务状态",
    description: "检查服务连接，排查使用问题",
  },
] as const;
