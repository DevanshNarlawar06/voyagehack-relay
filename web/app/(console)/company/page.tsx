"use client";

import { useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { Avatar, Badge, Button, Card, ErrorState, LoadingState, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { humanize, roleLabel } from "@/lib/format";
import type { Company } from "@/lib/types";

const SECTIONS = ["About", "People", "Who decides", "Policies"] as const;

/** Policies are short Markdown: headings, paragraphs and lists. Anything else is shown as written. */
function PolicyText({ text }: { text: string }) {
  return text.split(/\n{2,}/).map((block, index) => {
    const parts: ReactNode[] = [];
    const lines = block.split("\n");
    if (lines[0].startsWith("#")) parts.push(<h4 key="h" className="mt-4 mb-1 font-semibold">{lines.shift()?.replace(/^#+\s*/, "")}</h4>);
    const isList = lines.length > 0 && lines.every((line) => /^\s*[-*] |^\s{2,}/.test(line));
    if (isList) parts.push(<ul key="l" className="list-disc space-y-1 pl-5">{lines.map((line, at) => <li key={at}>{line.replace(/^\s*[-*] /, "")}</li>)}</ul>);
    else if (lines.length > 0) parts.push(<p key="p" className="mb-2 whitespace-pre-line">{lines.join("\n")}</p>);
    return <div key={index}>{parts}</div>;
  });
}

function About({ company }: { company: Company }) {
  const { profile } = company;
  const facts: [string, string][] = [
    ["Founded", String(profile.founded)],
    ["Employees", String(company.headcount)],
    ["Working week", `${profile.working_week.days}, ${profile.working_week.hours}`],
    ["Website", profile.website],
    ...profile.offices.map((office): [string, string] => [office.city, office.note]),
  ];
  return (
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <Card className="p-5">
        <h2 className="text-lg font-semibold">{profile.legal_name}</h2>
        <p className="mt-2 text-[15px]">{profile.about}</p>
        <h3 className="mt-5 font-semibold">What it values</h3>
        <ul className="mt-1 text-[15px]">{profile.values.map((value) => <li key={value}>{value}</li>)}</ul>
        <h3 className="mt-5 font-semibold">Grades</h3>
        <dl className="mt-1 text-[15px]">
          {Object.entries(profile.grades).map(([grade, meaning]) => (
            <div key={grade} className="flex gap-3 py-0.5"><dt className="w-8 text-muted-foreground">{grade}</dt><dd>{meaning}</dd></div>
          ))}
        </dl>
      </Card>
      <Card className="p-5">
        <dl className="divide-y divide-border text-[15px]">
          {facts.map(([label, value]) => (
            <div key={label} className="flex justify-between gap-4 py-2.5 first:pt-0"><dt className="text-muted-foreground">{label}</dt><dd className="text-right break-words">{value}</dd></div>
          ))}
        </dl>
        <h3 className="mt-4 font-semibold">Systems Relay works with</h3>
        <p className="mt-1 text-[15px]">{company.systems.map((system) => humanize(system.name)).join(", ")}</p>
      </Card>
    </div>
  );
}

export default function CompanyPage() {
  const [section, setSection] = useState<(typeof SECTIONS)[number]>("About");
  const query = useQuery({ queryKey: ["company"], queryFn: () => api.company(), staleTime: 60_000 });
  const company = query.data;
  return (
    <>
      <PageHeader
        title={company?.profile.short_name ?? "Company"}
        description={company && `${company.profile.tagline}.${company.profile.fictional ? " A made-up company. Every person and policy here is invented, and Relay reads all of it as data." : ""}`}
      />
      {query.isPending && <LoadingState label="Loading the company" />}
      {query.isError && <ErrorState error={query.error} onRetry={() => query.refetch()} />}
      {company && (
        <>
          <div role="group" aria-label="Sections" className="mb-5 flex flex-wrap gap-2">
            {SECTIONS.map((name) => (
              <Button key={name} size="sm" aria-pressed={section === name} variant={section === name ? "primary" : "secondary"} onClick={() => setSection(name)}>
                {name}
              </Button>
            ))}
          </div>
          {section === "About" && <About company={company} />}
          {section === "People" && (
            <div className="grid items-start gap-5 md:grid-cols-2">
              {company.org_chart.map((team) => (
                <Card key={team.department} className="p-5">
                  <h2 className="text-lg font-semibold">{team.department}</h2>
                  <p className="text-sm text-muted-foreground">{team.location}, {company.departments[team.department] ?? team.members.length} people</p>
                  <p className="mt-3 flex items-center gap-3 text-[15px]"><Avatar name={team.head} /><span><b className="font-semibold">{team.head}</b><br /><span className="text-sm text-muted-foreground">{team.head_title}</span></span></p>
                  <ul className="mt-3 space-y-1 border-t border-border pt-3 text-sm">{team.members.map((member) => <li key={member}>{member}</li>)}</ul>
                </Card>
              ))}
            </div>
          )}
          {section === "Who decides" && (
            <Card className="divide-y divide-border">
              {company.roles.map((person) => (
                <section key={person.name} className="grid gap-x-6 gap-y-2 p-5 md:grid-cols-[16rem_1fr]">
                  <div>
                    <h2 className="font-semibold">{person.name}</h2>
                    <p className="mt-1.5 flex flex-wrap gap-1.5">{person.roles.map((role) => <Badge key={role}>{roleLabel(role)}</Badge>)}</p>
                  </div>
                  <ul className="space-y-1 text-[15px]">
                    {person.decides.map((decision) => <li key={decision}>{decision}</li>)}
                    {person.decides.length === 0 && <li className="text-muted-foreground">No reserved decisions</li>}
                  </ul>
                </section>
              ))}
            </Card>
          )}
          {section === "Policies" && (
            <Card className="divide-y divide-border">
              {company.policies.map((policy) => (
                <details key={policy.id} className="group">
                  <summary className="px-5 py-4 font-semibold hover:bg-muted/60">
                    {policy.title}
                    <span className="ml-2 text-sm font-normal text-muted-foreground">used by {policy.used_by.map((name) => humanize(name).toLowerCase()).join(", ") || "people"}</span>
                  </summary>
                  <div className="max-w-3xl px-5 pb-5 text-[15px]"><PolicyText text={policy.text} /></div>
                </details>
              ))}
            </Card>
          )}
        </>
      )}
    </>
  );
}
