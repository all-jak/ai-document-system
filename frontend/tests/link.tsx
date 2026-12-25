/** Stands in for "next/link": a link and nothing else. */
export default function Link({ prefetch: _, ...rest }: { prefetch?: boolean }) {
  return <a {...rest} />;
}
