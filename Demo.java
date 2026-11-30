class Human
{
     private int age;
     private String name;
     public Human()
     {
       age = 22;
       name = "karthik";
     }
     
     public int getAge()
     {
        return age;

     }
     public void setAge(int a)
     {
        age = a;
     }
     public String getName()
     {
        return name;
     }
     public void  setName(String n)
     {
        name = n;
     }
     


     

}

public class Demo
{
    public static void main(String args[])
    {
        Human hum = new Human();
        Human hum2 = new Human();
        hum.setAge(22);
        hum.setName("reddt");
        
       
        System.out.println(hum.getName() + " : " +hum.getAge());
        System.out.println(hum2.getName() + " : " +hum.getAge());


    }
}