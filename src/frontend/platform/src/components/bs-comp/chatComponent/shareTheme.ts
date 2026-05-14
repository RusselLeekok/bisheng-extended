import type { CSSProperties } from "react";

export type ShareTheme = {
    backgroundColor?: string;
    fontColor?: string;
    fontSize?: string;
    userBubbleColor?: string;
    botBubbleColor?: string;
    userIcon?: string;
    botIcon?: string;
};

export const defaultShareTheme: Required<ShareTheme> = {
    backgroundColor: "#ffffff",
    fontColor: "#0D1638",
    fontSize: "14",
    userBubbleColor: "#EEF2FF",
    botBubbleColor: "#F5F6F8",
    userIcon: "",
    botIcon: "",
};

const themeKeys: (keyof ShareTheme)[] = [
    "backgroundColor",
    "fontColor",
    "fontSize",
    "userBubbleColor",
    "botBubbleColor",
    "userIcon",
    "botIcon",
];

const normalizeFontSize = (fontSize?: string) => {
    if (!fontSize) return undefined;
    return /^\d+(\.\d+)?$/.test(fontSize) ? `${fontSize}px` : fontSize;
};

export const compactShareTheme = (theme: ShareTheme = {}) => {
    return themeKeys.reduce((config, key) => {
        const value = theme[key];
        if (typeof value === "string" && value.trim()) {
            config[key] = value.trim();
        }
        return config;
    }, {} as ShareTheme);
};

export const parseShareTheme = (theme?: string | null): ShareTheme => {
    if (!theme) return {};

    try {
        const raw = JSON.parse(theme);
        if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};

        return compactShareTheme(raw);
    } catch {
        return {};
    }
};

export const appendShareThemeToUrl = (url: string, theme: ShareTheme = {}) => {
    const config = compactShareTheme(theme);
    if (!Object.keys(config).length) return url;

    const separator = url.includes("?") ? "&" : "?";
    return `${url}${separator}theme=${encodeURIComponent(JSON.stringify(config))}`;
};

export type ShareThemeStyle = CSSProperties & Record<`--${string}`, string | undefined>;

export const getShareThemeStyle = (theme: ShareTheme = {}): ShareThemeStyle => {
    const config = compactShareTheme(theme);

    return {
        "--share-bg": config.backgroundColor,
        "--share-text": config.fontColor,
        "--share-font-size": normalizeFontSize(config.fontSize),
        "--share-user-bubble": config.userBubbleColor,
        "--share-user-text": config.fontColor,
        "--share-bot-bubble": config.botBubbleColor,
    };
};

export const resolveShareAssetUrl = (url?: string) => {
    if (!url) return "";
    if (/^(https?:)?\/\//.test(url) || url.startsWith("data:")) return url;
    const baseUrl = __APP_ENV__.BASE_URL === "/" ? "" : __APP_ENV__.BASE_URL.replace(/\/$/, "");
    if (url.startsWith("icon/")) return `${baseUrl}/api/v1/upload/icon/preview?path=${encodeURIComponent(url)}`;
    if (baseUrl && url.startsWith(baseUrl)) return url;
    if (url.startsWith("/")) return `${baseUrl}${url}`;
    return `${baseUrl}/${url}`;
};
