import type { SearchFilters, SearchResult } from '../types.js';

export interface VectorStore {
  search(query: string, filters: SearchFilters, limit: number): Promise<SearchResult[]>;
  isEnabled(): boolean;
}

export class DisabledVectorStore implements VectorStore {
  isEnabled(): boolean {
    return false;
  }

  async search(_query: string, _filters: SearchFilters, _limit: number): Promise<SearchResult[]> {
    return [];
  }
}
