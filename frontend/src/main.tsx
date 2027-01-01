import {
  MutationCache,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router";
import { toast } from "sonner";
import { Shell } from "@/components/Shell";
import "@/index.css";
import { Home } from "@/pages/Home";
import { Missing } from "@/pages/Missing";

const client = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 2000 } },
  mutationCache: new MutationCache({
    onError: (error) => toast.error(error.message),
    // Almost every change shows in more than one place.
    onSuccess: () => client.invalidateQueries(),
  }),
});

const router = createBrowserRouter([
  {
    element: <Shell />,
    children: [
      { path: "/", element: <Home /> },
      { path: "*", element: <Missing /> },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
