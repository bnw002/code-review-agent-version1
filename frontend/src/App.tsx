import {
  Link,
  Navigate,
  Route,
  BrowserRouter as Router,
  Routes,
  useParams,
} from "react-router-dom";
import { Dashboard } from "./pages/Dashboard";
import { GlobalSettings } from "./pages/GlobalSettings";
import { RepositoryConfig } from "./pages/RepositoryConfig";
import { ReportView } from "./pages/ReportView";
import { ReviewHistory } from "./pages/ReviewHistory";
import { ReviewResults } from "./pages/ReviewResults";
import { Statistics } from "./pages/Statistics";

function ReviewPage() {
  const { repositoryId, reviewId } = useParams<{
    repositoryId: string;
    reviewId: string;
  }>();
  if (!repositoryId || !reviewId) return <Navigate to="/" replace />;

  return <ReviewResults repositoryId={repositoryId} reviewId={reviewId} />;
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
        <Link to="/">Dashboard</Link> | <Link to="/history">History</Link> |{" "}
        <Link to="/settings">Settings</Link>
      </nav>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/history" element={<ReviewHistory />} />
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