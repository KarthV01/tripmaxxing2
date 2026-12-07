import { NavLink, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import AccountPage from "./pages/Account";
import Group from "./pages/Group";
import Home from "./pages/Home";
import Itinerary from "./pages/Itinerary";
import Plan from "./pages/Plan";
import Preferences from "./pages/Preferences";

function Account() {
  const { user, loading, logout } = useAuth();
  if (loading) return null;
  if (!user) {
    return <NavLink to="/account" className="button nav-signin">Sign in</NavLink>;
  }
  return (
    <div className="account">
      {user.picture ? <img src={user.picture} alt="" /> : null}
      <span>{user.name}</span>
      <button type="button" className="text-button" onClick={() => void logout()}>
        Sign out
      </button>
    </div>
  );
}

export default function App() {
  const { user, loading, backendError } = useAuth();
  return (
    <div className="app">
      <header className="topbar">
        <NavLink to="/" className="brand">
          <span className="brand-mark" aria-hidden="true">✦</span>
          TripMaxxing
        </NavLink>
        <nav className="nav" aria-label="Main navigation">
          <NavLink to="/plan">Plan</NavLink>
          <NavLink to="/preferences">Preferences</NavLink>
          <NavLink to="/itinerary">Itinerary</NavLink>
          <NavLink to="/group">Group</NavLink>
        </nav>
        <div className="topbar-account"><Account /></div>
      </header>
      <main className="main">
        {backendError && <p className="error" role="alert">{backendError}</p>}
        {!loading && !backendError && <Routes key={user?.sub ?? "guest"}>
          <Route path="/" element={<Home />} />
          <Route path="/plan" element={<Plan />} />
          <Route path="/preferences" element={<Preferences />} />
          <Route path="/itinerary" element={<Itinerary />} />
          <Route path="/itinerary/:tripId" element={<Itinerary />} />
          <Route path="/account" element={<AccountPage />} />
          <Route path="/group" element={<Group />} />
          <Route path="/group/:groupId" element={<Group />} />
        </Routes>}
      </main>
    </div>
  );
}
