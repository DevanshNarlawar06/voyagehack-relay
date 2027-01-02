"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { LinkToSend } from "@/components/link-to-send";
import { Avatar, Badge, Button, Card, ErrorState, LoadingState, PageHeader, inputStyles } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { cn, roleLabel } from "@/lib/format";
import type { TeamMember } from "@/lib/types";

const FIELD = cn(inputStyles, "h-10 w-full px-3");

function InviteForm({ roles, onDone }: { roles: string[]; onDone: () => void }) {
  const client = useQueryClient();
  const [name, setName] = useState("");
  const invite = useMutation({
    mutationFn: api.inviteMember,
    onSuccess: () => void client.invalidateQueries({ queryKey: ["team"] }),
  });
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    invite.mutate({ name, email: String(form.get("email")), role: String(form.get("role")) });
  };
  if (invite.data) {
    return (
      <Card className="mb-5 p-5">
        <LinkToSend name={name} token={invite.data.token} />
        <Button variant="ghost" className="mt-3" onClick={onDone}>
          Done
        </Button>
      </Card>
    );
  }
  return (
    <Card className="mb-5 p-5">
      <form onSubmit={submit} className="grid gap-4 text-sm sm:grid-cols-3">
        <label className="grid gap-1.5">
          Name
          <input required maxLength={200} value={name} onChange={(event) => setName(event.target.value)} className={FIELD} />
        </label>
        <label className="grid gap-1.5">
          Work email
          <input required type="email" name="email" maxLength={320} className={FIELD} />
        </label>
        <label className="grid gap-1.5">
          Role
          <select name="role" defaultValue="hr_ops" className={FIELD}>
            {roles.map((role) => (
              <option key={role} value={role}>
                {roleLabel(role)}
              </option>
            ))}
          </select>
        </label>
        <div className="flex gap-2 sm:col-span-3">
          <Button type="submit" variant="primary" disabled={invite.isPending}>
            {invite.isPending ? "Creating…" : "Create link"}
          </Button>
          <Button variant="ghost" onClick={onDone}>
            Cancel
          </Button>
        </div>
        {invite.isError && (
          <p role="alert" className="text-danger sm:col-span-3">
            {errorMessage(invite.error)}
          </p>
        )}
      </form>
    </Card>
  );
}

function MemberRow({ member, canManage }: { member: TeamMember; canManage: boolean }) {
  const client = useQueryClient();
  const [asking, setAsking] = useState(false);
  const link = useMutation({ mutationFn: () => api.memberLink(member.email) });
  const remove = useMutation({
    mutationFn: () => api.removeMember(member.email),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["team"] }),
  });
  const error = link.error ?? remove.error;
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-2 px-5 py-3.5">
      <Avatar name={member.display_name} />
      <span className="min-w-0 flex-1 leading-snug">
        <span className="block font-semibold">{member.display_name}</span>
        <span className="block text-sm break-words text-muted-foreground">{member.roles.map(roleLabel).join(", ")}</span>
      </span>
      {member.you ? (
        <Badge tone="neutral">You</Badge>
      ) : !canManage ? null : asking ? (
        <span className="flex items-center gap-2 text-sm">
          Take away access?
          <Button size="sm" disabled={remove.isPending} onClick={() => remove.mutate()}>
            Yes, remove
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setAsking(false)}>
            Keep
          </Button>
        </span>
      ) : (
        <span className="flex gap-1">
          <Button size="sm" variant="ghost" disabled={link.isPending} onClick={() => link.mutate()} aria-label={`New link for ${member.display_name}`}>
            New link
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setAsking(true)} aria-label={`Remove ${member.display_name}`}>
            Remove
          </Button>
        </span>
      )}
      {link.data && <LinkToSend name={member.display_name} token={link.data.token} />}
      {error && (
        <p role="alert" className="w-full text-sm text-danger">
          {errorMessage(error)}
        </p>
      )}
    </li>
  );
}

export default function TeamPage() {
  const [adding, setAdding] = useState(false);
  const team = useQuery({ queryKey: ["team"], queryFn: () => api.team() });
  return (
    <>
      <PageHeader
        title="People with access"
        description="Who can sign in to run HR."
        actions={
          team.data && !adding && (
            <Button variant="primary" onClick={() => setAdding(true)}>
              Add someone
            </Button>
          )
        }
      />
      {adding && team.data && <InviteForm roles={team.data.roles} onDone={() => setAdding(false)} />}
      {team.isPending && <LoadingState label="Loading people" />}
      {team.isError && <ErrorState error={team.error} onRetry={() => team.refetch()} />}
      {team.data && (
        <Card>
          <ul className="divide-y divide-border">
            {team.data.members.map((member) => (
              <MemberRow key={member.email} member={member} canManage={team.data.can_manage} />
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}
