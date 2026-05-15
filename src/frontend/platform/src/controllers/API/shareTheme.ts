import { ShareTheme } from "@/components/bs-comp/chatComponent/shareTheme";
import axios from "../request";

export type ShareThemeResourceType = "skill" | "flow" | "assistant";

export const getShareThemeApi = async (
  resourceType: ShareThemeResourceType,
  resourceId: string
): Promise<{ theme: ShareTheme }> => {
  return await axios.get(`/api/v1/share-theme/${resourceType}/${resourceId}`);
};

export const saveShareThemeApi = async (
  resourceType: ShareThemeResourceType,
  resourceId: string,
  theme: ShareTheme
): Promise<{ theme: ShareTheme }> => {
  return await axios.put(`/api/v1/share-theme/${resourceType}/${resourceId}`, { theme });
};
