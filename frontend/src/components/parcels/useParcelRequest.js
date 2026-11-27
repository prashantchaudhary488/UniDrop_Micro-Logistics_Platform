import { useEffect, useState } from 'react';

export default function useParcelRequest(load) {
  const [result, setResult] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setResult({ load, data });
      },
      (error) => {
        if (!controller.signal.aborted) setResult({ load, error });
      },
    );
    return () => controller.abort();
  }, [load]);

  return result?.load === load ? result : { loading: true };
}
