import Link from "next/link";
import Icon from "./Icon";

interface Props {
  title: string;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  back?: { href: string; label: string };
}

export default function PageHeader({ title, description, actions, back }: Props) {
  return (
    <header className="page-head">
      {back && (
        <Link href={back.href} className="page-head__back">
          <Icon name="arrowLeft" size={15} /> {back.label}
        </Link>
      )}
      <div className="page-head__row">
        <div>
          <h1>{title}</h1>
          {description && <p className="page-head__desc">{description}</p>}
        </div>
        {actions && <div className="page-head__actions">{actions}</div>}
      </div>
    </header>
  );
}
