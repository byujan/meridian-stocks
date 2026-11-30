import { NavLink, Route, Routes } from "react-router-dom";
import PortfolioPage from "./pages/PortfolioPage";
import ResearchPage from "./pages/ResearchPage";
import StrategiesPage from "./pages/StrategiesPage";

export default function App() {
  return (
    <>
      <nav className="topnav">
        <span className="brand">Research Desk</span>
        <NavLink to="/" end>Research</NavLink>
        <NavLink to="/portfolio">Portfolio</NavLink>
        <NavLink to="/strategies">Strategies</NavLink>
      </nav>
      <Routes>
        <Route path="/" element={<ResearchPage />} />
        <Route path="/portfolio" element={<PortfolioPage />} />
        <Route path="/strategies" element={<StrategiesPage />} />
      </Routes>
    </>
  );
}
