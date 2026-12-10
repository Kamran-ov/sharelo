// Ticket 060: `/settings/bank-formats/new` and `/settings/bank-formats/:fid` — the editor as a
// page on both layouts (Settings › Bank formats › Create / Edit). Saving returns to the list.
import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { useMe } from "../auth";
import Icon from "../components/Icon";
import { LoadingBlock, QueryState } from "../components/ui";
import { useIsDesktop } from "../desktop/useIsDesktop";
import BankFormatEditor from "./BankFormatEditor";
import { BANK_FORMATS_HOME, useMyBankFormats } from "./BankFormatsSettings";

export default function BankFormatEditPage() {
  const { fid } = useParams();
  const [params] = useSearchParams();
  const desktop = useIsDesktop();
  const navigate = useNavigate();
  const { data: me } = useMe();
  const creating = fid === undefined;
  const list = useMyBankFormats(!creating && !!me?.profile);
  const back = params.get("from") ?? (desktop ? "/settings?section=bank-formats" : BANK_FORMATS_HOME);
  // load-state: the shell's me query; RequireAccess already shows its failure.
  if (!me) return <LoadingBlock label="settings" className="m-5" />;
  if (!me.profile) return <Navigate to="/groups" replace />;
  const done = () => navigate(back);

  const header = (title: string) => (
    <header className="flex items-center gap-2">
      <Link to={back} aria-label="Back to bank formats" className="flex size-11 items-center justify-center rounded-md text-muted">
        <Icon name="chevronLeft" />
      </Link>
      <h1 className="font-heading text-xl font-semibold">{title}</h1>
    </header>
  );

  return (
    <main className={desktop ? "flex flex-col gap-4 pb-10 pt-4" : "space-y-4 px-5 pb-8 pt-5"} data-desktop-screen="bank-format-editor" data-testid="bank-format-page">
      {creating ? (
        <>
          {header("New bank format")}
          <BankFormatEditor desktop={desktop} mode={{ kind: "create" }} onSaved={done} onCancel={done} />
        </>
      ) : (
        <QueryState query={list} label="your bank formats">
          {(rows) => {
            const format = rows.find((f) => String(f.id) === fid);
            if (!format) return <Navigate to={back} replace />;
            return (
              <>
                {header(`Edit ${format.name}`)}
                <BankFormatEditor key={format.id} desktop={desktop} mode={{ kind: "edit", format }} onSaved={done} onCancel={done} />
              </>
            );
          }}
        </QueryState>
      )}
    </main>
  );
}
