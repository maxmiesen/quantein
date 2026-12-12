import "@fontsource-variable/inter";
import "./globals.css";
export const metadata = {
  title: "quantein · Molecular workspace",
  description: "Private molecular docking and pose comparison",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        <link rel="stylesheet" href="/vendor/molstar.css" />
      </head>
      <body>{children}</body>
    </html>
  );
}
