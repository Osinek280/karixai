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
import { ConversationPage } from "@/pages/Conversation";
import { Conversations } from "@/pages/Conversations";
import { Home } from "@/pages/Home";
import { Missing } from "@/pages/Missing";
import { Creators } from "@/pages/Creators";
import { NewSearch } from "@/pages/NewSearch";
import { ProductPage } from "@/pages/Product";
import { Products } from "@/pages/Products";
import { Searches, SearchPage } from "@/pages/Searches";
import { SettingsPage } from "@/pages/Settings";

const client = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 2000 } },
  mutationCache: new MutationCache({
    // `silent` marks the forms that show the error themselves.
    onError: (error, _variables, _result, mutation) => {
      if (!mutation.meta?.silent) toast.error(error.message);
    },
    // Almost every change shows in more than one place.
    onSuccess: () => client.invalidateQueries(),
  }),
});

const router = createBrowserRouter([
  {
    element: <Shell />,
    children: [
      { path: "/", element: <Home /> },
      { path: "/produkty", element: <Products /> },
      { path: "/produkty/nowy", element: <ProductPage key="new" /> },
      { path: "/produkty/:id", element: <ProductPage /> },
      { path: "/wyszukiwania", element: <Searches /> },
      { path: "/wyszukiwania/nowe", element: <NewSearch /> },
      { path: "/wyszukiwania/:id", element: <SearchPage /> },
      { path: "/tworcy", element: <Creators /> },
      { path: "/rozmowy", element: <Conversations /> },
      { path: "/rozmowy/:id", element: <ConversationPage /> },
      { path: "/ustawienia", element: <SettingsPage /> },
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
