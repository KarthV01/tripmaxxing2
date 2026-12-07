import type { GroupForm, MemberProfile, SavedGroup } from "../types";
import { request, send } from "./client";

export const listGroups = () => request<SavedGroup[]>("/groups");
export const getGroup = (id: string) => request<SavedGroup>(`/groups/${id}`);
export const deleteGroup = (id: string) => request<void>(`/groups/${id}`, { method: "DELETE" });
export const addGroupMember = (id: string, member: MemberProfile) =>
  send<SavedGroup>(`/groups/${id}/members`, "POST", member);

export function saveGroup({ id, name, members }: GroupForm) {
  if (id) return send<SavedGroup>(`/groups/${id}`, "PUT", { name, members });
  return send<SavedGroup>("/groups", "POST", { name, members });
}
