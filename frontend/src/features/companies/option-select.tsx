import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

// A small select over a fixed set of labelled options.
export function OptionSelect<T extends string>({
  id,
  items,
  value,
  onChange,
  className = "w-40",
}: {
  id?: string;
  items: Partial<Record<T, string>>;
  value: T;
  onChange: (value: T) => void;
  className?: string;
}) {
  return (
    <Select items={items} value={value} onValueChange={(next) => next && onChange(next as T)}>
      <SelectTrigger id={id} className={className}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {(Object.entries(items) as [T, string][]).map(([key, text]) => (
          <SelectItem key={key} value={key}>
            {text}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
