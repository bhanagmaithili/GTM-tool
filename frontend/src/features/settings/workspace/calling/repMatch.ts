import type { AircallPerson, CallingRep } from "@/shared/api/generated/model";

/** An Aircall user with the rep's email, while none is saved for them. A suggestion only: nothing calls until an admin saves it. */
export function suggestedUser(rep: CallingRep, users: AircallPerson[]): AircallPerson | null {
  if (rep.aircall_user_id != null || !rep.email) return null;
  const email = rep.email.toLowerCase();
  return users.find((user) => user.email?.toLowerCase() === email) ?? null;
}

/** Every unsaved email match, for "Save all suggested matches". */
export function suggestions(reps: CallingRep[], users: AircallPerson[]): { rep: CallingRep; user: AircallPerson }[] {
  return reps.flatMap((rep) => {
    const user = suggestedUser(rep, users);
    return user ? [{ rep, user }] : [];
  });
}
