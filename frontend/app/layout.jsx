import "./globals.css";

export const metadata = {
  title: "Parivartan AI — Resume Tailoring",
  description: "AI-powered resume tailoring with honest, traceable rewrites.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
