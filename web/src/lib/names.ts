const SHORT: Record<string, string> = {
  'SPDR S&P 500 ETF Trust': 'S&P 500 ETF',
  'Invesco QQQ ETF': 'Nasdaq-100 ETF',
  'Alphabet Class A': 'Alphabet',
  'Meta Platforms': 'Meta',
  'Robinhood Markets': 'Robinhood',
  'Strategy': 'Strategy (MSTR)',
}
export const shortName = (n: string) => SHORT[n] || n

export const HERO_SLUG = 'spdr-s-p-500-etf-trust'

export const SITE = {
  github: 'https://github.com/kartsan03/underlay',
  x: 'https://x.com/CryptoBebra',
  video: '',
}
