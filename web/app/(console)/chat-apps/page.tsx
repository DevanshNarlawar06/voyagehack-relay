"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Badge, Button, Card, ErrorState, LoadingState, PageHeader } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { dateTime } from "@/lib/format";
import type { ChatApp, ChatAppName, ChatLinkCode } from "@/lib/types";

const APPS: Record<ChatAppName, { name: string; find: string; open: string }> = {
  slack: { name: "Slack", find: "In Slack, open a direct message with the Relay app.", open: "Open Slack" },
  discord: {
    name: "Discord",
    find: "Join your company's Discord server, then open a direct message with the Relay bot.",
    open: "Open the Discord server",
  },
  whatsapp: { name: "WhatsApp", find: "Open a chat with your company's Relay number.", open: "Open WhatsApp" },
};

function ConnectSteps({ app, code }: { app: ChatAppName; code: ChatLinkCode }) {
  const { find, open } = APPS[app];
  return (
    <div className="mt-4 rounded-md border border-border p-4 text-sm">
      <ol className="list-decimal space-y-2 pl-5">
        <li>
          {find}
          {code.open_url && (
            <>
              {" "}
              <a href={code.open_url} target="_blank" rel="noreferrer" className="font-semibold text-accent hover:underline">
                {open}
              </a>
            </>
          )}
        </li>
        <li>
          Send this message: <code className="font-semibold select-all">link {code.code}</code>
        </li>
      </ol>
      <p className="mt-3 text-muted-foreground">
        The code works once, until {dateTime(code.expires_at)}. Don&apos;t share it: whoever sends it is connected as you.
      </p>
      {api.isDemoData && (
        <p role="note" className="mt-2 text-muted-foreground">
          This is demo data, so the code is made up and nothing is sent.
        </p>
      )}
    </div>
  );
}

function AppCard({ row }: { row: ChatApp }) {
  const client = useQueryClient();
  const { name } = APPS[row.app];
  const [code, setCode] = useState<ChatLinkCode | null>(null);
  const connect = useMutation({ mutationFn: () => api.createChatLinkCode(row.app), onSuccess: setCode });
  const disconnect = useMutation({
    mutationFn: () => api.disconnectChatApp(row.app),
    onSuccess: () => {
      setCode(null);
      return client.invalidateQueries({ queryKey: ["chat-apps"] });
    },
  });
  const failed = connect.error ?? disconnect.error;

  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="font-semibold">{name}</h2>
        <Badge tone={row.linked ? "good" : "neutral"}>
          {row.linked ? "Connected" : row.ready ? "Not connected" : "Not set up yet"}
        </Badge>
        <div className="ml-auto">
          {row.linked ? (
            <Button size="sm" disabled={disconnect.isPending} onClick={() => disconnect.mutate()}>
              Disconnect {name}
            </Button>
          ) : (
            row.ready && (
              <Button size="sm" variant="secondary" disabled={connect.isPending} onClick={() => connect.mutate()}>
                {code ? "Get a new code" : `Connect ${name}`}
              </Button>
            )
          )}
        </div>
      </div>
      {!row.ready && !row.linked && (
        <p className="mt-2 text-sm text-muted-foreground">Whoever looks after Relay needs to add its keys first.</p>
      )}
      {code && !row.linked && <ConnectSteps app={row.app} code={code} />}
      {failed && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {errorMessage(failed)}
        </p>
      )}
    </Card>
  );
}

export default function ChatAppsPage() {
  // Checked again while the page is open, so it shows the connection soon after the code is sent.
  const apps = useQuery({ queryKey: ["chat-apps"], queryFn: () => api.chatApps(), refetchInterval: 5000 });
  return (
    <>
      <PageHeader
        title="Chat apps"
        description="Ask questions, get reminders and settle routine tasks from the app you already use."
      />
      <Card className="mb-5 p-5 text-sm">
        <p>
          Decisions about hiring, resignations, pay and personal data stay on this website. In Discord and WhatsApp you
          only get a short alert with a link, without names or details.
        </p>
      </Card>
      {apps.isPending && <LoadingState label="Loading chat apps" />}
      {apps.isError && <ErrorState error={apps.error} onRetry={() => apps.refetch()} />}
      <div className="grid gap-4">{apps.data?.map((row) => <AppCard key={row.app} row={row} />)}</div>
    </>
  );
}
