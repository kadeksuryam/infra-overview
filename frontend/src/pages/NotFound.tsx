import { useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";

export function NotFoundPage() {
  const navigate = useNavigate();
  return (
    <div className="text-center py-24">
      <div className="text-5xl mb-4 opacity-40">⬡</div>
      <h1 className="text-xl font-semibold mb-1">Page not found</h1>
      <p className="text-ui text-muted mb-6">
        The page you're looking for doesn't exist.
      </p>
      <Button onClick={() => navigate("/")}>Go to dashboard</Button>
    </div>
  );
}
