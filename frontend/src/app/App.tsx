export function App({ fixture }: { fixture: boolean }) {
  return (
    <>
      {fixture && (
        <p role="note" className="bg-warning-bg px-4 py-2 font-medium text-warning">
          Fixture data. Nothing on this page comes from the CareEvidence API.
        </p>
      )}
      <main className="p-4">
        <h1>CareEvidence AI</h1>
        <p>Synthetic workspace. The reviewer screens are not built yet.</p>
      </main>
    </>
  );
}
