import { Link } from "react-router-dom";

export function NotFoundPage() {
  return (
    <div className="text-center py-24">
      <div className="text-5xl mb-4">⬡</div>
      <h1 className="text-2xl font-semibold mb-2">Page not found</h1>
      <p className="text-muted mb-6">The page you're looking for doesn't exist.</p>
      <Link to="/" className="rounded border border-border px-3 py-2">
        Go to dashboard
      </Link>
    </div>
  );
}
