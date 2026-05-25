type AnyRecord = Record<string, any>;

const isObject = (value: unknown): value is AnyRecord => {
    return !!value && typeof value === "object" && !Array.isArray(value);
};

const parseJson = (value: unknown): AnyRecord => {
    if (typeof value !== "string" || !value.trim()) return isObject(value) ? value : {};

    try {
        const parsed = JSON.parse(value);
        return isObject(parsed) ? parsed : {};
    } catch {
        return {};
    }
};

const deepMerge = <T extends AnyRecord>(target: T, source: AnyRecord): T => {
    Object.keys(source).forEach((key) => {
        const sourceValue = source[key];
        const targetValue = target[key];

        if (isObject(targetValue) && isObject(sourceValue)) {
            deepMerge(targetValue, sourceValue);
            return;
        }

        if (sourceValue !== undefined && sourceValue !== null && sourceValue !== "") {
            target[key] = sourceValue;
        }
    });

    return target;
};

const firstString = (source: AnyRecord, keys: string[]) => {
    for (const key of keys) {
        const value = source[key];
        if (typeof value === "string" && value.trim()) return value.trim();
    }
    return undefined;
};

const normalizeBrandConfig = (source: AnyRecord): AnyRecord => {
    const brandConfig: AnyRecord = {};

    ["brandName", "linsightAgentName", "linsightFullName", "loadingIcon", "loadingAnimation", "logos", "links", "version", "text"]
        .forEach((key) => {
            if (source[key] !== undefined) brandConfig[key] = source[key];
        });

    const zh = firstString(source, [
        "appNameZh",
        "applicationNameZh",
        "applicationChineseName",
        "chineseName",
        "app_name_zh",
        "application_name_zh",
        "应用中文名称",
        "应用中文名"
    ]);
    const en = firstString(source, [
        "appNameEn",
        "applicationNameEn",
        "applicationEnglishName",
        "englishName",
        "app_name_en",
        "application_name_en",
        "应用英文名称",
        "应用英文名"
    ]);
    const ja = firstString(source, [
        "appNameJa",
        "applicationNameJa",
        "japaneseName",
        "app_name_ja",
        "application_name_ja",
        "应用日文名称",
        "应用日文名"
    ]);

    if (zh || en || ja) {
        brandConfig.brandName = {
            ...(isObject(brandConfig.brandName) ? brandConfig.brandName : {}),
            ...(zh ? { zh } : {}),
            ...(en ? { en } : {}),
            ...(ja ? { ja } : {})
        };
    }

    return brandConfig;
};

const resolveEndpoint = (endpoint: string) => {
    if (/^https?:\/\//.test(endpoint)) return endpoint;

    const appEnv = (globalThis as any).__APP_ENV__;
    const baseUrl = appEnv?.BASE_URL || import.meta.env.BASE_URL || "/";
    const normalizedBase = baseUrl === "/" ? "" : baseUrl.replace(/\/$/, "");
    return `${normalizedBase}/${endpoint.replace(/^\//, "")}`;
};

const updateDocumentBrand = () => {
    const config = window.BRAND_CONFIG || {};
    const lang = localStorage.getItem("i18nextLng") || navigator.language || "en-US";
    const brandName = lang.startsWith("zh")
        ? config.brandName?.zh
        : lang.startsWith("ja")
            ? config.brandName?.ja
            : config.brandName?.en;

    if (brandName) document.title = brandName;

    const faviconPath = config.logos?.favicon;
    const faviconLink = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
    if (faviconLink && faviconPath) {
        const appEnv = (globalThis as any).__APP_ENV__;
        const baseUrl = appEnv?.BASE_URL || "";
        faviconLink.href = /^https?:\/\//.test(faviconPath) ? faviconPath : `${baseUrl}${faviconPath}`;
    }

    const watermarkText = config.text?.watermark || config.brandName?.zh || config.brandName?.en;
    if (watermarkText) {
        document.documentElement.style.setProperty("--brand-watermark-text", `"${watermarkText}"`);
    }
};

export const loadBrandConfig = async () => {
    const localConfig = window.BRAND_CONFIG || {};
    const remoteConfig = {
        enabled: true,
        endpoint: "/api/v1/env",
        key: "brand",
        ...localConfig.remoteConfig
    };

    if (!remoteConfig.enabled) {
        updateDocumentBrand();
        return window.BRAND_CONFIG;
    }

    try {
        const response = await fetch(resolveEndpoint(remoteConfig.endpoint), {
            credentials: "include"
        });
        if (!response.ok) throw new Error(`Load brand config failed: ${response.status}`);

        const result = await response.json();
        const webConfig = parseJson(result?.data?.value ?? result?.value ?? result?.data);
        const remoteBrand = isObject(webConfig[remoteConfig.key])
            ? webConfig[remoteConfig.key]
            : webConfig;
        const normalizedBrand = normalizeBrandConfig(remoteBrand);

        if (Object.keys(normalizedBrand).length) {
            window.BRAND_CONFIG = deepMerge({ ...localConfig }, normalizedBrand);
        }
    } catch (error) {
        console.warn("Load remote brand config failed, using local brand config.", error);
    }

    updateDocumentBrand();
    return window.BRAND_CONFIG;
};
