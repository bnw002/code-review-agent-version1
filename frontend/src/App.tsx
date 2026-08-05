import {
  Link,
  Navigate,
  Route,
  BrowserRouter as Router,
  Routes,
  useNavigate,
  useParams,
} from "react-router-dom";
import { triggerReview } from "./api/client";
import { FindingsBrowser } from "./pages/FindingsBrowser";
import { GlobalSettings } from "./pages/GlobalSettings";
import { RepositoryConfig } from "./pages/RepositoryConfig";
import { RepositorySelector } from "./pages/RepositorySelector";
import { ReportView } from "./pages/ReportView";
import { ReviewProgress } from "./pages/ReviewProgress";
import { Statistics } from "./pages/Statistics";

function HomePage() {
  const navigate = useNavigate();

  async function handleSelectPullRequest(repositoryId: string, prNumber: number) {
    const trigger = await triggerReview({
      repository_id: repositoryId,
      target: { type: "pull_request", pr_number: prNumber },
    });
    navigate(`/repos/${repositoryId}/reviews/${trigger.review_id}`);
  }

  return <RepositorySelector onSelectPullRequest={handleSelectPullRequest} />;
}

function ReviewPage() {
  const { repositoryId, reviewId } = useParams<{
    repositoryId: string;
    reviewId: string;
  }>();
  if (!repositoryId || !reviewId) return <Navigate to="/" replace />;

  return (
    <div>
      <ReviewProgress reviewId={reviewId} />
      <FindingsBrowser reviewId={reviewId} />
      <p>
        <Link to={`/repos/${repositoryId}/reviews/${reviewId}/report`}>
          View full report
        </Link>
      </p>
    </div>
  );
}

function ReportPage() {
  const { reviewId } = useParams<{ reviewId: string }>();
  if (!reviewId) return <Navigate to="/" replace />;
  return <ReportView reviewId={reviewId} />;
}

function RepositoryConfigPage() {
  const { repositoryId } = useParams<{ repositoryId: string }>();
  if (!repositoryId) return <Navigate to="/" replace />;
  return <RepositoryConfig repositoryId={repositoryId} />;
}

function StatisticsPage() {
  const { repositoryId } = useParams<{ repositoryId: string }>();
  if (!repositoryId) return <Navigate to="/" replace />;
  return <Statistics repositoryId={repositoryId} />;
}

export function App() {
  return (
    <Router>
      <nav>
        <Link to="/">Repositories</Link> | <Link to="/settings">Settings</Link>
      </nav>
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route
          path="/repos/:repositoryId/reviews/:reviewId"
          element={<ReviewPage />}
        />
        <Route
          path="/repos/:repositoryId/reviews/:reviewId/report"
          element={<ReportPage />}
        />
        <Route path="/repos/:repositoryId/config" element={<RepositoryConfigPage />} />
        <Route path="/repos/:repositoryId/stats" element={<StatisticsPage />} />
        <Route path="/settings" element={<GlobalSettings />} />
      </Routes>
    </Router>
  );
}