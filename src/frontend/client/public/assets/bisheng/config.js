window.BRAND_CONFIG = {
    remoteConfig: {
        enabled: true,
        endpoint: "/api/v1/env",
        key: "brand"
    },

    // 1. 系统品牌名称
    brandName: {
        zh: "融达信数据",
        en: "RDX"
    },

    // 2. 灵思智能体
    linsightAgentName: {
        zh: "灵思",
        en: "Linsight"
    },

    // 3. 灵思中英文结合展示名
    linsightFullName: {
        zh: "灵思Linsight",
        en: "Linsight"
    },

    // 4. Loading 图标配置
    // 支持相对路径 (如 /branding/loading.gif) 或 完整的 URL (如 https://cdn.com/icon.png)
    loadingIcon: "/assets/loading.gif",
    loadingAnimation: "", // animate-spin | animate-ping | animate-pulse | animate-bounce

    logos: {
        favicon: "/assets/bisheng/favicon-1.ico",                           // 网站图标（浏览器标签页图标）
    }
};
