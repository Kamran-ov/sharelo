import { Link } from "react-router-dom";

import CategoriesManager from "../components/CategoriesManager";
import Icon from "../components/Icon";

/** Settings → Categories on the phone (058). */
export default function CategorySettings() {
  return (
    <main className="space-y-4 px-5 pb-8 pt-5" data-testid="category-settings">
      <header className="flex items-center gap-2">
        <Link to="/settings" aria-label="Back to settings" className="flex size-11 items-center justify-center rounded-md text-muted">
          <Icon name="chevronLeft" />
        </Link>
        <h1 className="font-heading text-xl font-semibold">Categories</h1>
      </header>
      <CategoriesManager />
    </main>
  );
}
