import { useState, type FormEvent } from "react";
import { Navigate } from "react-router-dom";
import { GoogleSignInButton, useAuth } from "../auth";

export default function AccountPage() {
  const { user, authenticate, signInReady } = useAuth();
  const [register, setRegister] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (user) return <Navigate to="/" replace />;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      await authenticate(String(data.get("email")), String(data.get("password")),
        register ? String(data.get("name")) : undefined);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not sign in.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <h1>{register ? "Create an account" : "Sign in"}</h1>
      <form className="form" onSubmit={submit}>
        {register && <label>Name<input name="name" autoComplete="name" maxLength={200} required /></label>}
        <label>Email<input name="email" type="email" autoComplete="email" maxLength={254} required /></label>
        <label>Password<input name="password" type="password" minLength={8} maxLength={256}
          autoComplete={register ? "new-password" : "current-password"} required /></label>
        {error && <p className="error" role="alert">{error}</p>}
        <button className="button" disabled={busy}>{register ? "Create account" : "Sign in"}</button>
        <button type="button" className="text-button" disabled={busy}
          onClick={() => { setError(""); setRegister(!register); }}>
          {register ? "Sign in instead" : "Create an account"}
        </button>
        {signInReady && <GoogleSignInButton className="button secondary">Continue with Google</GoogleSignInButton>}
      </form>
    </section>
  );
}
