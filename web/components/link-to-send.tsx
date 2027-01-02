"use client";

import { Check, Copy } from "lucide-react";
import { useState } from "react";

import { Button, inputStyles } from "@/components/ui";
import { cn } from "@/lib/format";

/** A one-time sign-in link, shown once so it can be sent to the person. */
export function LinkToSend({ name, token }: { name: string; token: string }) {
  const [copied, setCopied] = useState(false);
  const link = `${window.location.origin}/join?token=${token}`;
  return (
    <div role="status" className="w-full">
      <p className="text-sm">
        Send this link to <span className="font-semibold">{name}</span>. It works once, for three days.
      </p>
      <div className="mt-2 flex gap-2">
        <input
          readOnly
          aria-label={`Sign-in link for ${name}`}
          value={link}
          onFocus={(event) => event.target.select()}
          className={cn(inputStyles, "h-9 min-w-0 flex-1 px-3 text-sm")}
        />
        <Button
          onClick={() => {
            void navigator.clipboard.writeText(link).then(() => setCopied(true));
          }}
        >
          {copied ? <Check className="size-4" aria-hidden /> : <Copy className="size-4" aria-hidden />}
          {copied ? "Copied" : "Copy"}
        </Button>
      </div>
    </div>
  );
}
