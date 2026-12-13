import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Library } from "../creative/types";

export function useLibrary(slug: string) {
  return useQuery({
    queryKey: ["workspace", slug, "library"], retry: false,
    queryFn: ({signal}) => api<Library>("/api/accounts/"+encodeURIComponent(slug)+"/creative-library", "GET", undefined, {signal}),
  });
}
