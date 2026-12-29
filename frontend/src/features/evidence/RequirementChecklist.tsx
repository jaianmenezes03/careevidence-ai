import { CaretDownIcon } from "@phosphor-icons/react";
import { useSearchParams } from "react-router";

import type { DraftsApi, Requirement } from "../../api/proposed/drafts";
import { REQUIREMENT_PARAM } from "../../app/screens";
import { requirementStatuses } from "../../shared/requirementStatuses";
import { Badge } from "../../shared/ui/Badge";
import { cn } from "../../shared/ui/cn";
import { RequirementDetails } from "./RequirementDetails";

interface RequirementChecklistProps {
  api: DraftsApi;
  requirements: Requirement[];
}

export function RequirementChecklist({ api, requirements }: RequirementChecklistProps) {
  const [params, setParams] = useSearchParams();
  const openId = params.get(REQUIREMENT_PARAM);

  const toggle = (id: string) => {
    setParams(
      (current) => {
        if (id === openId) current.delete(REQUIREMENT_PARAM);
        else current.set(REQUIREMENT_PARAM, id);
        return current;
      },
      { preventScrollReset: true },
    );
  };

  return (
    <ul aria-labelledby="requirements" className="flex flex-col gap-2">
      {requirements.map((requirement) => {
        const { requirement_id: id, status, summary } = requirement;
        const open = id === openId;
        const { label, tone } = requirementStatuses[status];
        return (
          <li key={id} className="rounded-sm border border-line bg-surface">
            <h3 className="font-sans text-[14px]">
              <button
                type="button"
                aria-expanded={open}
                onClick={() => {
                  toggle(id);
                }}
                className="flex min-h-11 w-full flex-wrap items-center gap-x-3 gap-y-1 rounded-sm px-4 py-3 text-left -outline-offset-2 hover:bg-surface-subtle"
              >
                <span className="min-w-0 flex-1 break-words">{id}</span>
                <Badge tone={tone}>{label}</Badge>
                <CaretDownIcon aria-hidden size={14} className={cn(open && "rotate-180")} />
              </button>
            </h3>
            <p className="px-4 pb-3 text-secondary">{summary}</p>
            {open && <RequirementDetails api={api} requirement={requirement} />}
          </li>
        );
      })}
    </ul>
  );
}
